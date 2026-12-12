#!/usr/bin/env python3
"""Worker snapshot contract against guest-local literal paths and Git smart HTTP."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import errno
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import signal
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from plugin_core_probe import manifest, parse_guest_args, put_json, require, run_probe
from workspace_guard import require_disk_backed_paths


STORE = Path(__file__).resolve().parents[1] / "python" / "plugin-install-store.py"
sys.path.insert(0, str(STORE.parent))
import plugin_source_snapshot as worker_snapshot


def reject_constant(token):
    raise ValueError(f"Worker receipt was not valid JSON: {token}")


def fixture_git_env():
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return env


def git(*args):
    return subprocess.check_output(["git", *args], env=fixture_git_env(), stderr=subprocess.PIPE, text=True, timeout=15).strip()


def publish(source, version, names):
    rows = []
    for name in names:
        target = source / name
        if target.exists():
            # The second commit changes the same literal payload files.
            data = json.loads((target / "manifest.json").read_text())
            data["version"] = version
            put_json(target / "manifest.json", data)
        else:
            manifest(target, name, version)
        rows.append(json.loads((target / "manifest.json").read_text()))
    put_json(source / "registry.json", {"plugins": rows})


def init_source(source, names):
    git("init", "-q", str(source))
    for key, value in (("user.name", "Fixture"), ("user.email", "fixture@example.invalid"),
                       ("uploadpack.allowFilter", "true"), ("uploadpack.allowAnySHA1InWant", "true")):
        git("-C", str(source), "config", key, value)
    publish(source, "1.0.0", names)
    git("-C", str(source), "add", ".")
    git("-C", str(source), "commit", "-qm", "old catalog")
    return git("-C", str(source), "rev-parse", "HEAD")


def hold_pack(sent):
    def send_prefix(handler, data):
        start = data.index(b"\x01PACK") + 1
        packet_bytes = int(data[start - 5:start - 1], 16)
        handler.wfile.write(data[:start - 5 + packet_bytes])
        sent.set()
        handler.connection.settimeout(12)
        while handler.connection.recv(65536):
            pass

    return send_prefix


@contextmanager
def stalled_tls():
    """Accept a real ClientHello, but never start the HTTP transfer."""
    hello = Event()
    with socket.create_server(("127.0.0.1", 0)) as server:
        def receive_hello():
            server.settimeout(7)
            connection, _ = server.accept()
            with connection:
                if connection.recv(1) == b"\x16":
                    hello.set()
                    while connection.recv(65536):
                        pass

        thread = Thread(target=receive_hello)
        thread.start()
        try:
            yield f"https://127.0.0.1:{server.getsockname()[1]}/source.git", hello
        finally:
            thread.join()


def process_tree(pid):
    path = Path(f"/proc/{pid}")
    try:
        command = (path / "comm").read_text().strip()
        children = (path / f"task/{pid}/children").read_text().split()
        tasks = {pid: (command, os.getpgid(pid), len(list((path / "fd").iterdir())))}
    except (FileNotFoundError, ProcessLookupError):
        return {}
    for child in children:
        tasks.update(process_tree(int(child)))
    return tasks


def retire_fixture_worker(process):
    if process.poll() is not None:
        return
    process.send_signal(signal.SIGTERM)
    try:
        process.communicate(timeout=8)
    except subprocess.TimeoutExpired:
        groups = {group for pid, (_, group, _) in process_tree(process.pid).items()
                  if pid != process.pid and group != os.getpgrp()}
        for group in groups:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.kill()
        process.wait(timeout=5)


def cache_contents(repo):
    return {str(path.relative_to(repo)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in repo.rglob("*") if path.is_file()}


def inject_exchange_failure(number, interruption):
    # Inject the syscall result, not a filesystem name or a replacement of the
    # publication function. All real directory renames still use the guest FS.
    ctypes = worker_snapshot.ctypes
    cdll = ctypes.CDLL
    rename = Path.rename

    def exchange(*_):
        ctypes.set_errno(number)
        return -1

    def library(*args, **kwargs):
        libc = cdll(*args, **kwargs)
        libc.renameat2 = exchange
        return libc

    def rename_path(path, target):
        installing = path.name == "bare" and worker_snapshot.OID.fullmatch(target.name)
        if installing and interruption == "before-install":
            os._exit(73)
        if installing and interruption == "install-error":
            raise OSError(errno.EIO, "fixture refused installation", target)
        result = rename(path, target)
        if installing and interruption == "after-install":
            os._exit(73)
        return result

    ctypes.CDLL = library
    Path.rename = rename_path


@contextmanager
def held_fifo_reader(fifo):
    # Keep a writer open without sending bytes. The worker cannot reach EOF
    # or produce an ordinary valid catalog/manifest until this scope exits.
    until = time.monotonic() + 5
    while True:
        try:
            fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            break
        except OSError as error:
            if error.errno != errno.ENXIO or time.monotonic() >= until:
                raise
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)


@contextmanager
def smart_http(project_root, send_pack=None, offline=None):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.git_backend()

        def do_POST(self):
            self.git_backend()

        def git_backend(self):
            url = urlsplit(self.path)
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            requests.append((url.path, body))
            if offline is not None and offline.is_set():
                self.send_error(503, "Fixture offline")
                return
            env = dict(fixture_git_env(), GIT_PROJECT_ROOT=str(project_root), GIT_HTTP_EXPORT_ALL="1",
                       PATH_INFO=url.path, QUERY_STRING=url.query, REQUEST_METHOD=self.command,
                       CONTENT_TYPE=self.headers.get("Content-Type", ""), CONTENT_LENGTH=str(len(body)),
                       HTTP_GIT_PROTOCOL=self.headers.get("Git-Protocol", ""))
            response = subprocess.check_output(["git", "http-backend"], env=env, input=body, timeout=15)
            headers, data = response.split(b"\r\n\r\n", 1)
            fields = [line.decode().split(": ", 1) for line in headers.split(b"\r\n")]
            status = next((int(value.split()[0]) for key, value in fields if key == "Status"), 200)
            self.send_response(status)
            for key, value in fields:
                if key != "Status":
                    self.send_header(key, value)
            self.end_headers()
            if send_pack and b"0011command=fetch" in body:
                send_pack(self, data, url.path, body)
            else:
                self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get("TMPDIR"))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="snapshot-")))
        self.env = dict(os.environ, XDG_CACHE_HOME=str(self.work / "cache"), GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")

    def test_blocked_literal_reads_return_typed_cancellation(self):
        literal = self.work / "literal source"
        (literal / "one").mkdir(parents=True)
        snapshot = json.dumps({"kind": "local", "path": str(literal)})
        catalog = literal / "registry.json"
        manifest_file = literal / "one" / "manifest.json"
        os.mkfifo(catalog)
        os.mkfifo(manifest_file)
        for action, fifo, args in (
            ("catalog-source", catalog, ("file://" + str(literal),)),
            ("catalog", catalog, (snapshot,)),
            ("stage-source", manifest_file, (snapshot, "one")),
            ("stage", manifest_file, ("one", snapshot)),
        ):
            with self.subTest(action=action), self.stall_worker(action, *args) as process, held_fifo_reader(fifo):
                process.terminate()
                stdout, stderr = process.communicate(timeout=3)
                self.assertEqual((process.returncode, stderr), (1, ""))
                outcome = json.loads(stdout, parse_constant=reject_constant)
                self.assertEqual((outcome["v"], outcome["ok"], outcome["code"], outcome["phase"]),
                                 (1, False, "source-stalled", "acquire"), outcome)
                self.assertNotIn("value", outcome)
                folder = self.work / "installed" / "one"
                self.assertFalse((folder / ".versions.json").exists())
                self.assertFalse((folder / ".stage").exists())
                self.assertEqual(list(folder.glob(".download-*")), [])

    def exchange_fixture_stage(self, snapshot, number, interruption=""):
        launch = ("import runpy, sys; test, store, number, interruption = sys.argv[1:5]; "
                  "sys.path[:0] = [test.rsplit('/',1)[0], store.rsplit('/',1)[0]]; "
                  "runpy.run_path(test)['inject_exchange_failure'](int(number), interruption); "
                  "sys.argv = [store] + sys.argv[5:]; runpy.run_path(store,run_name='__main__')")
        return subprocess.run([sys.executable, "-B", "-c", launch, __file__, STORE, str(number), interruption,
                               "stage-source", self.work / "installed", json.dumps(snapshot), "one"],
                              env=self.env, capture_output=True, text=True, timeout=25)

    def test_unsupported_exchange_publishes_or_recovers_complete_snapshot(self):
        for name, number, interruption in (
            ("unsupported", errno.EOPNOTSUPP, ""),
            ("before", errno.EINVAL, "before-install"),
            ("after", errno.ENOSYS, "after-install"),
            ("install-error", errno.EOPNOTSUPP, "install-error"),
            ("unrelated", errno.EACCES, ""),
        ):
            with self.subTest(case=name):
                source = self.work / f"{name}.git"
                init_source(source, ("one",))
                offline = Event()
                with smart_http(self.work, offline=offline) as (base, requests):
                    url = f"{base}/{name}.git/.git"
                    snapshot = self.worker("catalog-source", url)["snapshot"]
                    cache = Path(self.env["XDG_CACHE_HOME"]) / "atmosphera/plugin-sources" / hashlib.sha256(url.encode()).hexdigest()
                    repo = cache / snapshot["commit"]
                    before = cache_contents(repo)
                    self.assertTrue(before)
                    result = self.exchange_fixture_stage(snapshot, number, interruption)
                    if interruption.endswith("-install"):
                        self.assertEqual((result.returncode, result.stdout, result.stderr), (73, "", ""), result)
                        self.assertEqual(repo.exists(), interruption == "after-install")
                    else:
                        outcome = json.loads(result.stdout, parse_constant=reject_constant)
                        if name in ("install-error", "unrelated"):
                            self.assertEqual((result.returncode, outcome["code"], result.stderr), (1, "filesystem", ""), result)
                        else:
                            self.assertEqual((result.returncode, outcome["ok"], result.stderr), (0, True, ""), outcome)
                            self.assert_staged(outcome["value"], snapshot, ("one",))
                    offline.set()
                    request_count = len(requests)
                    self.assertEqual(self.worker("catalog", json.dumps(snapshot))["plugins"][0]["id"], "one")
                    if name in ("unsupported", "after"):
                        self.assertGreater(cache_contents(repo).keys(), before.keys())
                        self.assertEqual(self.worker("stage", "one", json.dumps(snapshot))["version"], "1.0.0")
                    else:
                        self.assertEqual(cache_contents(repo), before)
                    self.assertEqual(len(requests), request_count)
                    self.assertEqual(list(cache.iterdir()), [repo])

    def receipt(self, action, *args, budget=None, eviction_error=False, succeeds=True):
        launcher = [STORE] if budget is None else ["-c", (
            "import runpy,sys; p=sys.argv.pop(1); sys.path.insert(0,p.rsplit('/',1)[0]); "
            "import plugin_source_snapshot as s; s.CACHE_BYTES=int(sys.argv.pop(1)); "
            "runpy.run_path(p,run_name='__main__')"), STORE, str(budget)]
        if eviction_error:
            launcher = ["-c", """import errno, runpy, shutil, sys
from pathlib import Path
store = sys.argv[1]
sys.path.insert(0, str(Path(store).parent))
remove = shutil.rmtree
def rmtree(path, *args, **kwargs):
    path = Path(path)
    if path.name.startswith(('.acquire-', '.evict-')) and (path / 'retired/protected').is_dir():
        raise PermissionError(errno.EACCES, 'Permission denied', path)
    return remove(path, *args, **kwargs)
shutil.rmtree = rmtree
sys.argv = sys.argv[1:]
runpy.run_path(store, run_name='__main__')
""", STORE]
        command = [sys.executable, "-B", *launcher, action, self.work / "installed", *args]
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=55)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1, result)
        self.assertEqual(result.stderr, "", result)
        outcome = json.loads(lines[0], parse_constant=reject_constant)
        self.assertEqual(result.returncode, 0 if succeeds else 1, outcome)
        self.assertIs(outcome["ok"], succeeds, outcome)
        return outcome

    def worker(self, action, *args, **options):
        return self.receipt(action, *args, **options)["value"]

    def assert_staged(self, value, snapshot, keys, version="1.0.0"):
        self.assertEqual(value["snapshot"], snapshot)
        self.assertEqual([row["key"] for row in value["rows"]], list(keys))
        for row in value["rows"]:
            self.assertTrue(row["outcome"]["ok"], row)
            self.assertEqual(row["outcome"]["value"]["version"], version)

    @contextmanager
    def stall_worker(self, action, *args, seconds=3):
        # Change only the fixture's clock budget, not the code paths under test.
        launch = ("import resource, runpy, sys; "
                  "resource.setrlimit(resource.RLIMIT_NOFILE, (1024, resource.getrlimit(resource.RLIMIT_NOFILE)[1])); "
                  "sys.path.insert(0, sys.argv[1]); import plugin_source_snapshot as snapshot; "
                  "snapshot.STALL_SECONDS = int(sys.argv[2]); sys.argv = sys.argv[3:]; "
                  "runpy.run_path(sys.argv[0], run_name='__main__')")
        command = [sys.executable, "-B", "-c", launch, STORE.parent, str(seconds), STORE,
                   action, self.work / "installed", *args]
        process = subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            yield process
        finally:
            try:
                retire_fixture_worker(process)
            finally:
                process.stdout.close()
                process.stderr.close()

    def test_fixture_cleanup_escalates_for_unresponsive_worker(self):
        process = Mock(pid=101)
        process.poll.return_value = None
        process.communicate.side_effect = subprocess.TimeoutExpired("worker", 8)
        with (patch(__name__ + ".process_tree", return_value={101: ("worker", 88, 4), 102: ("git", 102, 5),
                                                              103: ("index-pack", 102, 5), 104: ("subprocess", 88, 4)}),
              patch.object(os, "getpgrp", return_value=88), patch.object(os, "killpg") as kill_group):
            retire_fixture_worker(process)
        process.send_signal.assert_called_once_with(signal.SIGTERM)
        kill_group.assert_called_once_with(102, signal.SIGKILL)
        process.kill.assert_called_once_with()
        process.wait.assert_called_once_with(timeout=5)

    def assert_stalled(self, process, tasks, guard):
        self.assertGreaterEqual(len(tasks), 2, tasks)
        self.assertEqual(len({group for _, group, _ in tasks.values()}), 1, tasks)
        for pid, (_command, _group, fds) in tasks.items():
            self.assertLess(fds, 1024, tasks)
            self.assertIn("Max open files            1024", Path(f"/proc/{pid}/limits").read_text())
        try:
            stdout, stderr = process.communicate(timeout=guard)
        except subprocess.TimeoutExpired:
            self.fail(f"Git stall did not produce a receipt without intervention: {process_tree(process.pid)}")
        self.assertEqual(process.returncode, 1, (stdout, stderr))
        self.assertEqual(stderr, "")
        self.assertEqual(len(stdout.splitlines()), 1, stdout)
        outcome = json.loads(stdout)
        self.assertEqual((outcome["v"], outcome["ok"], outcome["code"], outcome["phase"]),
                         (1, False, "source-stalled", "acquire"), outcome)
        self.assertFalse(any(Path(f"/proc/{pid}").exists() for pid in tasks), tasks)
        self.assertFalse(list(self.work.rglob(".acquire-*")))
        self.assertFalse(list(self.work.rglob(".plugin-source-*")))
        self.assertFalse(list(self.work.rglob("tmp_pack_*")))

    def test_resolve_retires_group_when_tls_handshake_stalls(self):
        with stalled_tls() as (url, hello), self.stall_worker("resolve", url, seconds=30) as process:
            self.assertTrue(hello.wait(5), "Git did not send a TLS ClientHello")
            tasks = process_tree(process.pid)
            del tasks[process.pid]
            self.assertIn("git-remote-http", {name for name, _, _ in tasks.values()}, tasks)
            self.assert_stalled(process, tasks, guard=35)

    def test_resolve_retires_mid_pack_and_removes_incomplete_cache_repo(self):
        init_source(self.work / "source.git", ["one"])
        sent = Event()
        def stall_pack(handler, data, _path, _body):
            hold_pack(sent)(handler, data)

        with smart_http(self.work, send_pack=stall_pack) as (server, requests):
            with self.stall_worker("resolve", server + "/source.git") as process:
                self.assertTrue(sent.wait(5), "Git did not receive a pack prefix")
                self.assertEqual(len(list(self.work.rglob(".acquire-*"))), 1)
                tasks = process_tree(process.pid)
                del tasks[process.pid]
                self.assert_stalled(process, tasks, guard=8)
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests), 1)

    def test_stage_source_retires_mid_pack_without_publishing(self):
        source = self.work / "source.git"
        init_source(source, ["one", "two"])
        (source / "two" / "sample.bin").write_bytes(os.urandom(256 * 1024))
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "pack with several sideband packets")
        sent = Event()
        stall = Event()
        interrupt = hold_pack(sent)

        def send_selected_pack(handler, data, _path, _body):
            if stall.is_set():
                interrupt(handler, data)
            else:
                handler.wfile.write(data)

        with smart_http(self.work, send_pack=send_selected_pack) as (server, requests):
            snapshot = self.worker("resolve", server + "/source.git")
            repo, = (self.work / "cache").rglob(snapshot["commit"])
            published = cache_contents(repo)
            catalog = self.worker("catalog", json.dumps(snapshot))
            old = self.work / "old"
            publish(old, "0.9.0", ["one", "two"])
            for plugin in ("one", "two"):
                self.worker("stage", plugin, json.dumps({"kind": "local", "path": str(old)}))
                self.worker("activate", plugin, "0.9.0", "")
            before = len(requests)
            selected = [self.worker("read", plugin) for plugin in ("one", "two")]
            stall.set()
            with self.stall_worker("stage-source", json.dumps(snapshot), "one", "two") as process:
                self.assertTrue(sent.wait(5), "Git did not receive a pack prefix")
                tasks = process_tree(process.pid)
                del tasks[process.pid]
                self.assert_stalled(process, tasks, guard=8)
            self.assertEqual(cache_contents(repo), published)
            self.assertEqual(self.worker("catalog", json.dumps(snapshot)), catalog)
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests[before:]), 1)
            self.assertEqual([self.worker("read", plugin) for plugin in ("one", "two")], selected)
            stall.clear()
            stale = repo.parent / ".acquire-interrupted"
            stale.mkdir()
            (stale / "arbitrary-unpublished-state").write_bytes(b"partial")
            before_retry = len(requests)
            self.assert_staged(self.worker("stage-source", json.dumps(snapshot), "one", "two"), snapshot, ("one", "two"))
            self.assertFalse(stale.exists())
            self.assertFalse(list(self.work.rglob(".acquire-*")))
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests[before_retry:]), 1)
            self.assertEqual(self.worker("stage", "one", json.dumps(snapshot))["version"], "1.0.0")
            self.assertEqual(self.worker("stage", "two", json.dumps(snapshot))["version"], "1.0.0")

    def test_retire_git_fails_closed_if_killed_leader_does_not_exit(self):
        process = Mock(pid=12)
        process.wait.side_effect = subprocess.TimeoutExpired("git", worker_snapshot.REAP_SECONDS)
        with patch.object(worker_snapshot.os, "killpg") as kill_group:
            with self.assertRaisesRegex(worker_snapshot.StoreFailure, "leader did not retire"):
                worker_snapshot.retire_git(process)
        kill_group.assert_called_once_with(12, signal.SIGKILL)
        process.wait.assert_called_once_with(timeout=worker_snapshot.REAP_SECONDS)

    def test_retire_git_fails_closed_if_killed_descendant_does_not_exit(self):
        process = Mock(pid=12)
        with (patch.object(worker_snapshot.os, "killpg"),
              patch.object(worker_snapshot.os, "waitpid", return_value=(0, 0)) as reap,
              patch.object(worker_snapshot.time, "monotonic", side_effect=[0, worker_snapshot.REAP_SECONDS])):
            with self.assertRaisesRegex(worker_snapshot.StoreFailure, "descendants did not retire"):
                worker_snapshot.retire_git(process)
        reap.assert_called_once_with(-12, os.WNOHANG)

    def test_local_descriptor_reads_live_files_without_git_or_cache(self):
        source = self.work / "literal 'path' %"
        publish(source, "1.0.0", ["one"])
        snapshot = self.worker("resolve", "file://" + str(source))
        self.assertEqual(snapshot, {"kind": "local", "path": str(source)})
        descriptor = json.dumps(snapshot)
        self.assertEqual(self.worker("catalog", descriptor)["plugins"][0]["version"], "1.0.0")
        self.assert_staged(self.worker("stage-source", descriptor, "one"), snapshot, ("one",))
        self.assertEqual(self.worker("stage", "one", descriptor)["version"], "1.0.0")
        self.worker("activate", "one", "1.0.0", "")
        publish(source, "2.0.0", ["one"])
        self.assertEqual(self.worker("stage", "one", descriptor)["version"], "2.0.0")
        self.assertFalse((self.work / "cache" / "atmosphera" / "plugin-sources").exists())

    def test_damaged_commit_is_reacquired_once(self):
        source = self.work / "source.git"
        commit = init_source(source, ["one"])
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            snapshot = self.worker("resolve", url)
            repo = next(self.work.glob(f"cache/atmosphera/plugin-sources/*/{commit}"))
            for file in (repo / "objects" / "pack").glob("*.pack"):
                file.unlink()
            before = len(requests)
            repaired = self.receipt("resolve", url)
            self.assertEqual(repaired["value"], snapshot)
            self.assertEqual(repaired["detail"].count("source-cache: reacquiring damaged snapshot:"), 1)
            self.assertEqual(sum(f"want {commit}\n".encode() in body for _, body in requests[before:]), 1)
            before = len(requests)
            self.assertEqual(self.worker("catalog", json.dumps(snapshot))["plugins"][0]["id"], "one")
            self.assertEqual(len(requests), before)
            self.assertFalse(list(repo.parent.glob(".acquire-*")))

    def test_cache_prunes_by_age_size_and_revision_count(self):
        source = self.work / "sources"
        source.mkdir()
        now = 2_000_000_000
        names = {}
        for i, (name, age, size) in enumerate((("active", 11, 3), ("old", 11, 1), ("large", 1, 8),
                                                ("newest", 2, 2), ("second", 3, 1), ("excess", 4, 1))):
            path = source / f"{i:040x}"
            path.mkdir()
            (path / "data").write_bytes(b"x" * size)
            os.utime(path, (now - age, now - age))
            names[name] = path
        with (patch.object(worker_snapshot.time, "time", return_value=now),
              patch.object(worker_snapshot, "CACHE_AGE", 10), patch.object(worker_snapshot, "CACHE_BYTES", 10),
              patch.object(worker_snapshot, "CACHE_REVISIONS", 3)):
            worker_snapshot.prune_cache(source, names["active"])
        self.assertEqual(set(source.iterdir()), {names[name] for name in ("active", "newest", "second")})

    def test_eviction_failure_preserves_staging_and_reports_warning(self):
        for warm in (False, True):
            with self.subTest(warm=warm):
                source = self.work / f"source-{warm}.git"
                init_source(source, ("one",))
                offline = Event()
                with smart_http(self.work, offline=offline) as (base, requests):
                    url = f"{base}/{source.name}/.git"
                    snapshot = self.worker("catalog-source", url)["snapshot"]
                    descriptor = json.dumps(snapshot)
                    if warm:
                        self.worker("stage-source", descriptor, "one")
                        offline.set()
                    cache = Path(self.env["XDG_CACHE_HOME"]) / "atmosphera/plugin-sources" / hashlib.sha256(url.encode()).hexdigest()
                    repo = cache / snapshot["commit"]
                    before = cache_contents(repo)
                    blocked = cache / ("f" * 40) / "protected"
                    blocked.mkdir(parents=True)
                    (blocked / "data").write_text("retired contents")
                    os.utime(blocked.parent, (0, 0))
                    request_count = len(requests)
                    for _ in range(2):
                        outcome = self.receipt("stage-source", descriptor, "one", eviction_error=True)
                        self.assert_staged(outcome["value"], snapshot, ("one",))
                        warning = outcome["warning"]
                        self.assertEqual((warning["v"], warning["ok"], warning["phase"], warning["code"]),
                                         (1, False, "evict", "source-cache"))
                        self.assertIn("Permission denied", warning["detail"])
                        self.assertEqual(cache_contents(repo), before)
                        self.assertFalse(list(cache.glob(".acquire-*")))
                    self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests[request_count:]), 0 if warm else 2)

    def test_git_descriptor_pins_catalog_and_all_six_stages(self):
        names = [f"payload-{index}" for index in range(6)]
        source = self.work / "source.git"
        old_head = init_source(source, names)
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            snapshot = self.worker("resolve", url)
            self.assertEqual(snapshot, {"kind": "git", "url": url, "commit": old_head})
            descriptor = json.dumps(snapshot)
            self.assertEqual([row["version"] for row in self.worker("catalog", descriptor)["plugins"]], ["1.0.0"] * 6)
            self.assertEqual(self.worker("resolve", url), snapshot)
            publish(source, "2.0.0", names)
            git("-C", str(source), "commit", "-qam", "new catalog")
            before = len(requests)
            self.assert_staged(self.worker("stage-source", descriptor, *names), snapshot, names)
            pack_requests = [body for _, body in requests[before:] if b"0011command=fetch" in body]
            self.assertEqual(len(pack_requests), 1, requests[before:])
            before = len(requests)
            self.assert_staged(self.worker("stage-source", descriptor, *names), snapshot, names)

            def stage(name):
                return self.worker("stage", name, descriptor)["version"]

            with ThreadPoolExecutor(max_workers=2) as executor:
                self.assertEqual(list(executor.map(stage, names)), ["1.0.0"] * 6)
            self.assertEqual(len(requests), before, requests)
            old_snapshot_wants = [body for _, body in requests if f"want {old_head}\n".encode() in body]
            self.assertEqual(len(old_snapshot_wants), 1, requests)
            new = self.worker("resolve", url)
            self.assertNotEqual(new["commit"], old_head)
            self.assertEqual(self.worker("catalog", json.dumps(new))["plugins"][0]["version"], "2.0.0")

    def test_exact_head_ignores_suffix_refs_and_hook_location(self):
        source = self.work / "source.git"
        hook = self.work / "hook.git"
        git("init", "--bare", str(hook))
        with patch.dict(os.environ, {"GIT_DIR": str(hook), "GIT_WORK_TREE": str(self.work)}):
            head = init_source(source, ["one"])
            git("-C", str(source), "tag", "release/HEAD")
            with smart_http(self.work) as (url, _):
                self.assertEqual(self.worker("resolve", url + "/source.git")["commit"], head)
        self.assertFalse((hook / "refs/heads/master").exists())

    def test_retention_quota_allows_one_oversized_selected_pack(self):
        source = self.work / "source.git"
        names = ("one", "two")
        init_source(source, names)
        rng = random.Random(7)
        for name in names:
            (source / name / "sample").write_bytes(rng.randbytes(128 * 1024))
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "selected assets")
        budget = 220 * 1024
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            for name in names:
                with patch.dict(self.env, {"XDG_CACHE_HOME": str(self.work / name)}):
                    snapshot = self.worker("resolve", url, budget=budget)
                    receipt = self.worker("stage-source", json.dumps(snapshot), name, budget=budget)
                    self.assert_staged(receipt, snapshot, (name,))
                    repo, = (self.work / name).rglob(snapshot["commit"])
                    self.assertLessEqual(worker_snapshot.cache_size(repo), budget)
                    self.assertTrue(any((repo / "objects/pack").glob("*.pack")))
            snapshot = self.worker("resolve", url, budget=budget)
            repo, = (self.work / "cache").rglob(snapshot["commit"])
            published = cache_contents(repo)
            before = len(requests)
            receipt = self.worker("stage-source", json.dumps(snapshot), *names, budget=budget)
            self.assert_staged(receipt, snapshot, names)
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests[before:]), 1)
            self.assertEqual(cache_contents(repo), published)
            self.assertFalse(list(self.work.rglob(".acquire-*")))
            self.assertFalse(list(self.work.rglob(".plugin-source-*")))
        for name in names:
            self.assertEqual(self.worker("activate", name, "1.0.0", "")["manifest"]["version"], "1.0.0")
            self.assertEqual((self.work / "installed" / name / "1.0.0/sample").read_bytes(), (source / name / "sample").read_bytes())

    def test_git_catalog_follows_links_inside_the_pinned_tree(self):
        source = self.work / "source.git"
        init_source(source, ["one"])
        (source / "registry.json").rename(source / "plugins-index.json")
        (source / "registry.json").symlink_to("plugins-index.json")
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "linked catalog")
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            result = self.worker("catalog-source", url)
            self.assertEqual(result["catalog"]["plugins"][0]["id"], "one")
            before = len(requests)
            self.assertEqual(self.worker("catalog", json.dumps(result["snapshot"])), result["catalog"])
            self.assertEqual(len(requests), before)
            put_json(self.work / "outside.json", result["catalog"])
            command = [sys.executable, "-B", STORE, "catalog-source", self.work / "installed", url]
            for target in ("../outside.json", str(self.work / "outside.json"), "registry.json", "missing"):
                with self.subTest(target=target):
                    (source / "registry.json").unlink()
                    (source / "registry.json").symlink_to(target)
                    git("-C", str(source), "add", ".")
                    git("-C", str(source), "commit", "-qm", "invalid catalog link")
                    refused = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=55)
                    self.assertEqual(refused.returncode, 1, refused)
                    outcome = json.loads(refused.stdout)
                    self.assertEqual((outcome["code"], outcome["phase"]), ("catalog-invalid", "catalog-source"))
            self.assertEqual(self.worker("catalog", json.dumps(result["snapshot"])), result["catalog"])

    def test_catalog_link_budgets_count_depth_and_aggregate_work(self):
        snapshot = {"commit": "pinned"}
        tree = {"registry.json": ("120000 blob link", b"docs/index.json"),
                "docs": ("040000 tree dir", None),
                "docs/index.json": ("100644 blob catalog", None)}

        def read_tree(*args, **_):
            if args[0] == "cat-file":
                return tree["registry.json"][1]
            path = args[-1].removeprefix(":(literal)")
            return (tree[path][0] + "\t" + path + "\0").encode()

        with patch.object(worker_snapshot, "run_git", side_effect=read_tree):
            for work, depth in ((2, 1), (3, 0), (3, 1)):
                with (self.subTest(work=work, depth=depth),
                      patch.object(worker_snapshot, "CATALOG_LINK_WORK", work, create=True),
                      patch.object(worker_snapshot, "CATALOG_LINK_DEPTH", depth, create=True)):
                    if work == 3 and depth == 1:
                        self.assertEqual(worker_snapshot.catalog_blob(None, snapshot, Mock()), b"catalog")
                    else:
                        with self.assertRaisesRegex(worker_snapshot.StoreFailure, "Catalog link .* limit") as error:
                            worker_snapshot.catalog_blob(None, snapshot, Mock())
                        self.assertEqual(error.exception.code, "catalog-invalid")

    def test_git_stage_admits_link_using_a_later_contained_link(self):
        source = self.work / "source.git"
        init_source(source, ["one"])
        plugin = source / "one"
        (plugin / "docs/sections").mkdir(parents=True)
        (plugin / "docs/sections/entry").write_text("nested guide")
        (plugin / "guide.txt").write_text("root guide")
        (plugin / "a-guide").symlink_to("z-sections/../../guide.txt")
        (plugin / "z-sections").symlink_to("docs/sections")
        self.assertEqual((plugin / "a-guide").read_text(), "root guide")
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "relative documentation link")
        with smart_http(self.work) as (server, _):
            snapshot = self.worker("resolve", server + "/source.git")
            self.assert_staged(self.worker("stage-source", json.dumps(snapshot), "one"), snapshot, ("one",))
        self.worker("activate", "one", "1.0.0", "")
        self.assertEqual((self.work / "installed/one/1.0.0/a-guide").read_text(), "root guide")

    def test_malformed_manifest_fails_one_row_without_poisoning_batch_json(self):
        source = self.work / "source"
        publish(source, "1.0.0", ("bad", "good"))
        snapshot = {"kind": "local", "path": str(source)}
        bad_manifest = source / "bad" / "manifest.json"
        original = json.loads(bad_manifest.read_text())
        original["metadata"]["probe"] = "number-sentinel"
        for token in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            with self.subTest(token=token):
                bad_manifest.write_text(json.dumps(original).replace('"number-sentinel"', token))
                value = self.worker("stage-source", json.dumps(snapshot), "bad", "good")
                self.assertEqual(value["snapshot"], snapshot)
                bad, good = value["rows"]
                self.assertEqual((bad["key"], good["key"]), ("bad", "good"))
                failure = bad["outcome"]
                self.assertEqual((failure["ok"], failure["code"], failure["phase"]),
                                 (False, "payload-invalid", "stage"))
                self.assertNotIn("value", failure)
                self.assertFalse((self.work / "installed/bad/.stage").exists())
                self.assertTrue(good["outcome"]["ok"], good)
                self.assertEqual(good["outcome"]["value"]["version"], "1.0.0")
        self.assertEqual(self.worker("activate", "good", "1.0.0", "")["manifest"]["version"], "1.0.0")

    def test_cold_filtered_seed_fetches_selected_payload(self):
        source = self.work / "source.git"
        init_source(source, ["one", "two"])
        with smart_http(self.work) as (server, requests):
            result = self.worker("seed", "one", server + "/source.git")
            self.assertEqual(result["manifest"]["version"], "1.0.0")
            self.assertEqual((self.work / "installed/one/1.0.0/Main.qml").read_bytes(),
                             (source / "one/Main.qml").read_bytes())
            self.assertFalse((self.work / "installed/two").exists())
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests), 2)

    def test_oversized_unfiltered_catalog_and_seed_discard_private_repo(self):
        source = self.work / "source.git"
        init_source(source, ["one"])
        git("-C", str(source), "config", "uploadpack.allowFilter", "false")
        (source / "unselected").write_bytes(random.Random(17).randbytes(160 * 1024))
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "unfiltered remote")
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            result = self.worker("catalog-source", url, budget=100 * 1024)
            self.assertEqual(result["catalog"]["plugins"][0]["id"], "one")
            self.assertFalse(list((self.work / "cache").rglob(result["snapshot"]["commit"])))
            self.assertFalse(list(self.work.rglob(".acquire-*")))
            self.assertEqual(sum(b"0011command=fetch" in body for _, body in requests), 1)
            self.assertEqual(self.worker("seed", "one", url, budget=100 * 1024)["manifest"]["version"], "1.0.0")
            self.assertFalse(list(self.work.rglob(".acquire-*")))
            self.assertFalse(list((self.work / "cache").rglob(result["snapshot"]["commit"])))

    def test_split_resolve_refuses_pin_if_catalog_cannot_be_retained(self):
        source = self.work / "source.git"
        init_source(source, ["one"])
        with smart_http(self.work) as (server, _):
            outcome = self.receipt("resolve", server + "/source.git", budget=1, succeeds=False)
        self.assertEqual(outcome["code"], "source-cache", outcome)
        self.assertIn("catalog-source", outcome["detail"])
        self.assertNotIn("value", outcome)
        self.assertFalse(list(self.work.rglob(".acquire-*")))

    def test_split_resolve_keeps_retained_catalog_after_failed_eviction(self):
        init_source(self.work / "source.git", ["one"])
        with smart_http(self.work) as (server, requests):
            url = server + "/source.git"
            snapshot = self.worker("resolve", url)
            cache = next((self.work / "cache").rglob(snapshot["commit"])).parent
            blocked = cache / ("f" * 40) / "protected"
            blocked.mkdir(parents=True)
            os.utime(blocked.parent, (0, 0))
            before = len(requests)
            outcome = self.receipt("resolve", url, eviction_error=True)
            self.assertEqual(outcome["value"], snapshot)
            self.assertEqual((outcome["warning"]["code"], outcome["warning"]["phase"]), ("source-cache", "evict"))
            self.assertFalse(any(b"0011command=fetch" in body for _, body in requests[before:]))
        self.assertEqual(self.worker("catalog", json.dumps(snapshot))["plugins"][0]["id"], "one")

    def test_offline_stage_refuses_unavailable_payload_before_staging(self):
        init_source(self.work / "source.git", ["one"])
        with smart_http(self.work) as (server, requests):
            snapshot = self.worker("resolve", server + "/source.git")
            descriptor = json.dumps(snapshot)
            self.assertEqual(self.worker("catalog", descriptor)["plugins"][0]["id"], "one")
            before_stage = list(requests)
            outcome = self.receipt("stage", "one", descriptor, succeeds=False)
            self.assertEqual(outcome["code"], "source-cache", outcome)
            self.assertIn("stage-source", outcome["detail"])
            self.assertEqual(requests, before_stage)
            self.assertFalse((self.work / "installed/one").exists())
            self.assert_staged(self.worker("stage-source", descriptor, "one"), snapshot, ("one",))
        self.assertEqual(self.worker("stage", "one", descriptor)["version"], "1.0.0")

    def test_payload_matches_pinned_checkout_attributes(self):
        source = self.work / "source.git"
        init_source(source, ["one"])
        (source / ".gitattributes").write_text("*.txt text eol=crlf\n*.txt export-ignore\n")
        (source / "one/.gitattributes").write_text("nested.txt eol=lf\n")
        for name in ("root.txt", "nested.txt"):
            (source / "one" / name).write_bytes(b"first\nsecond\n")
        git("-C", str(source), "add", ".")
        git("-C", str(source), "commit", "-qm", "checkout attributes")
        checkout = self.work / "checkout"
        git("clone", "-q", str(source), str(checkout))
        self.assertEqual((checkout / "one/root.txt").read_bytes(), b"first\r\nsecond\r\n")
        self.assertEqual((checkout / "one/nested.txt").read_bytes(), b"first\nsecond\n")

        with smart_http(self.work) as (server, _):
            snapshot = self.worker("resolve", server + "/source.git")
            (source / ".gitattributes").write_text("*.txt text eol=lf\n")
            git("-C", str(source), "commit", "-qam", "move branch attributes")
            self.assert_staged(self.worker("stage-source", json.dumps(snapshot), "one"), snapshot, ("one",))
        self.assertEqual(self.worker("stage", "one", json.dumps(snapshot))["version"], "1.0.0")
        self.worker("activate", "one", "1.0.0", "")
        for name in ("root.txt", "nested.txt"):
            self.assertEqual((self.work / "installed/one/1.0.0" / name).read_bytes(),
                             (checkout / "one" / name).read_bytes())


def seed_settings_sources(work, server):
    config = work / "config"
    keys = {}
    sources = []
    states = {}
    for label, plugins in (("bad", ("bad-one", "bad-two")), ("good", ("invalid", "valid"))):
        repo = work / (label + ".git")
        init_source(repo, plugins)
        url = server + "/" + repo.name
        sources.append({"name": label, "url": url, "enabled": True})
        for plugin in plugins:
            key = hashlib.sha256(url.encode()).hexdigest()[:6] + ":" + plugin
            keys[plugin] = key
            states[key] = {"enabled": True, "sourceUrl": url}
            folder = config / "plugins" / key
            manifest(folder / "0.9.0", plugin, "0.9.0")
            put_json(folder / ".versions.json", {"active": "0.9.0", "previous": None})
        if label == "bad":
            (repo / "bad-two" / "sample.bin").write_bytes(os.urandom(256 * 1024))
        else:
            # The malformed number belongs to one payload, not to the catalog
            # or the shared stage receipt that must carry the healthy sibling.
            path = repo / "invalid" / "manifest.json"
            invalid = json.loads(path.read_text())
            invalid["metadata"]["probe"] = float("nan")
            path.write_text(json.dumps(invalid))
        git("-C", str(repo), "add", ".")
        git("-C", str(repo), "commit", "-qm", "test payloads")
    put_json(config / "plugins.json", {"version": 6, "sources": sources, "states": states})
    (config / "settings").mkdir()
    put_json(config / "settings" / "general.json", {"language": "en"})
    return keys


def settings_fault(source, work, output, environment):
    sent, offline = Event(), Event()
    pack_finished = Event()
    wants = {}
    interrupt = hold_pack(sent)

    def send_pack(handler, data, path, body):
        if path.startswith("/bad.git/") and wants["bad"] in body:
            interrupt(handler, data)
            pack_finished.set()
        else:
            if path.startswith("/good.git/") and wants["good"] in body:
                require(sent.wait(8) and not pack_finished.is_set(), "good source missed held bad prefetch")
            handler.wfile.write(data)

    # Keep the native probe's existing outer guard; only shorten this case's
    # watchdog budget. The worker TLS test separately uses the full budget.
    wrapper = work / "worker.py"
    wrapper.write_text("import os, runpy, sys\nfrom pathlib import Path\n"
                       "store = Path(__file__).with_name('store-fixture.py')\n"
                       "sys.path.insert(0, str(store.parent))\nimport plugin_source_snapshot as snapshot\n"
                       "snapshot.STALL_SECONDS = 8\n"
                       "sys.argv[0] = str(store)\nrunpy.run_path(str(store), run_name='__main__')\n")
    with smart_http(work, send_pack=send_pack, offline=offline) as (server, requests):
        keys = seed_settings_sources(work, server)
        for label, relative in (("bad", "bad-two/sample.bin"), ("good", "invalid/manifest.json")):
            wants[label] = ("want " + git("-C", str(work / (label + ".git")), "hash-object", relative) + "\n").encode()
        marker = work / "offline"
        stop = Event()

        def stop_serving():
            if pack_finished.wait(20) and not stop.is_set():
                offline.set()
                marker.touch()

        thread = Thread(target=stop_serving)
        thread.start()
        try:
            rc, log = run_probe(source, work, output, "plugin-source-settings-fault.qml",
                                dict(environment, SNAPSHOT_FIXTURE_KEYS=json.dumps(keys), SNAPSHOT_FIXTURE_OFFLINE=str(marker),
                                     XDG_CACHE_HOME=str(work / "source-cache"), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"),
                                {"Scripts/python/plugin-install-store.py": wrapper,
                                 "Scripts/python/store-fixture.py": STORE})
        finally:
            stop.set()
            pack_finished.set()
            thread.join()
    require(rc == 0 and "PLUGIN_SOURCE_SETTINGS_PASS" in log, "native two-source fault failed; see run.log")
    for label in ("bad", "good"):
        selected = [body for _, body in requests if wants[label] in body]
        require(len(selected) == 1, f"expected one selected pack request from {label}")
    require(sum(b"0011command=fetch" in body for _, body in requests) == 6, "unexpected Git traffic or repeated fetch")
    source_failures = [line for line in log.splitlines() if "operation=update-source " in line and "code=source-stalled" in line]
    require(len(source_failures) == 1 and "detail=" in source_failures[0], "expected one source report with private diagnostic")
    require(log.index("HEALTHY_SOURCE_PUBLISHED") < log.index(source_failures[0]), "healthy source did not publish before stall report")
    require(not list(work.rglob(".acquire-*")), "acquisition scratch survived")
    versions = {name: json.loads((work / "config" / "plugins" / key / ".versions.json").read_text())["active"]
                for name, key in keys.items()}
    require(set(versions.values()) == {"0.9.0"}, f"offline rollback or preserved on-disk selection wrong: {versions}")
    print("PASS: one stalled source report, healthy publication before stall, invalid sibling isolated, and offline rollback")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--settings-fault"]:
        del sys.argv[1]
        source, output, environment = parse_guest_args(__doc__, loader_workspace=True)
        with tempfile.TemporaryDirectory(prefix="p-") as temporary:
            settings_fault(source, Path(temporary), output, environment)
    else:
        unittest.main()
