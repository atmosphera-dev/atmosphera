"""Resolve immutable Git source descriptors and prepare their local payloads."""
from contextlib import contextmanager, nullcontext
import ctypes
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
ENTRY = re.compile(r"[a-zA-Z0-9_-]+")
STALL_SECONDS = 30
REAP_SECONDS = 5
CACHE_AGE = 30 * 86400
CACHE_BYTES = 256 * 1024 * 1024
CACHE_REVISIONS = 4
ACQUIRE_PREFIX = ".acquire-"
PREVIOUS_PREFIX = ".previous-"
EVICT_PREFIX = ".evict-"


class StoreFailure(ValueError):
    def __init__(self, code, detail, phase=None):
        super().__init__(detail)
        self.code = code
        self.phase = phase


class SourceCacheError(StoreFailure):
    def __init__(self, detail):
        super().__init__("source-cache", detail, "acquire")


class SourceCancelled(StoreFailure):
    def __init__(self):
        super().__init__("source-stalled", "Source acquisition cancelled", "acquire")


def retire_git(process):
    # Do not reap the group leader before signalling the group it owns.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + REAP_SECONDS
    try:
        process.wait(timeout=REAP_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise StoreFailure("internal", "Git leader did not retire after SIGKILL", "acquire") from error
    while True:
        try:
            reaped, _ = os.waitpid(-process.pid, os.WNOHANG)
        except ChildProcessError:
            return
        if not reaped:
            if time.monotonic() >= deadline:
                raise StoreFailure("internal", "Git descendants did not retire after SIGKILL", "acquire")
            time.sleep(0.01)


def enable_reaping():
    # Like the image worker, adopt Git's orphaned helpers so their teardown
    # (including reaping) is complete before publishing the store receipt.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "Could not own Git descendants")


def git_diagnostic(code, detail):
    if re.search(r"Operation too slow|Timeout was reached", detail, re.IGNORECASE):
        return StoreFailure("source-stalled", detail, "acquire")
    if re.search(r"returned error: (401|403)|authentication failed|not our ref|not allowed", detail, re.IGNORECASE):
        return StoreFailure("source-rejected", detail, "acquire")
    return StoreFailure("source-unreachable", detail or f"Git exited {code}", "acquire")


def read_git(process, output, network):
    stdout, stderr = bytearray(), bytearray()
    last = time.monotonic()
    with selectors.DefaultSelector() as selector:
        if process.stdout:
            selector.register(process.stdout, selectors.EVENT_READ, stdout)
        selector.register(process.stderr, selectors.EVENT_READ, stderr)
        # waitid observes an exit without reaping: even an exited group leader
        # must keep its identity until retire_git has signalled the group.
        while selector.get_map():
            check_cancelled()
            for key, _ in selector.select(0.25):
                block = os.read(key.fd, 65536)
                if block:
                    key.data.extend(block)
                    if key.data is stderr and len(stderr) > 8192:
                        del stderr[:-8192]
                    last = time.monotonic()
                else:
                    selector.unregister(key.fileobj)
            if network and time.monotonic() - last >= STALL_SECONDS:
                raise StoreFailure("source-stalled", "Git stopped making progress", "acquire")
        while (exit_info := os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)) is None:
            check_cancelled()
            if network and time.monotonic() - last >= STALL_SECONDS:
                raise StoreFailure("source-stalled", "Git stopped making progress", "acquire")
            time.sleep(0.05)
    code = exit_info.si_status if exit_info.si_code == os.CLD_EXITED else -exit_info.si_status
    return code, bytes(stdout) if output is None else b"", stderr.decode(errors="replace").strip()


def run_git(*args, repo=None, source=None, data=None, output=None, checkout=None):
    check_cancelled()
    try:
        enable_reaping()
    except OSError as error:
        raise StoreFailure("internal", str(error), "acquire") from error
    network = source is not None
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", LC_ALL="C",
               GIT_ALLOW_PROTOCOL="file:http:https:ssh:git" if network else "")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    env.update(GIT_HTTP_LOW_SPEED_LIMIT="1", GIT_HTTP_LOW_SPEED_TIME=str(STALL_SECONDS))
    command = ["git", "-c", "protocol.version=2", "-c", "gc.auto=0", "-c", "maintenance.auto=false",
               "-c", "fetch.negotiationAlgorithm=noop", "-c", "fetch.recurseSubmodules=false"]
    if repo is not None:
        command.extend(["--git-dir", repo])
    if checkout is not None:
        worktree, commit, index = checkout
        # Only repository-supplied declarative attributes apply. In particular,
        # a remote attribute cannot opt into a locally configured smudge driver.
        for key in tuple(env):
            if key.startswith("GIT_CONFIG"):
                env.pop(key)
        env.update(GIT_INDEX_FILE=str(index), GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1")
        command.extend(["--work-tree", worktree, f"--attr-source={commit}", "-c", f"core.attributesFile={os.devnull}"])
    with tempfile.TemporaryFile() if data is not None else nullcontext(None) as input_file:
        if input_file is not None:
            input_file.write(data)
            input_file.seek(0)
        try:
            process = subprocess.Popen(command + list(args), env=env, start_new_session=True,
                                       stdin=input_file or subprocess.DEVNULL, stderr=subprocess.PIPE,
                                       stdout=output if output is not None else subprocess.PIPE)
        except FileNotFoundError as error:
            raise StoreFailure("internal", str(error), "acquire") from error
        # Defer asynchronous cancellation during the ownership handoff. The
        # worker handler only records the signal; it never raises in Popen.
        try:
            # libcurl's low-speed timer covers transfer, not TLS setup or a
            # Git helper that hangs outside libcurl. Any invocation allowed to
            # use a transport must also have the worker's inactivity guard.
            code, stdout, detail = read_git(process, output, network)
        finally:
            try:
                retire_git(process)
            finally:
                if process.stdout:
                    process.stdout.close()
                process.stderr.close()
        check_cancelled()
        if code:
            raise git_diagnostic(code, detail) if network else SourceCacheError(detail or f"Git exited {code}")
        return stdout


_cancelled = False
_interrupt_local_io = False


def cancel_source(_signal, _frame):
    global _cancelled
    if not _cancelled:
        _cancelled = True
        if _interrupt_local_io:
            raise SourceCancelled()


def check_cancelled():
    if _cancelled:
        raise SourceCancelled()


@contextmanager
def local_source_io():
    # Raising here prevents Python from restarting an interrupted local read.
    # Git child handoff and filesystem publication use flag-only cancellation.
    global _interrupt_local_io
    previous = _interrupt_local_io
    try:
        _interrupt_local_io = True
        check_cancelled()
        yield
    finally:
        _interrupt_local_io = previous
    check_cancelled()


def local_path(path):
    with local_source_io():
        if isinstance(path, str) and "\0" not in path and Path(path).is_absolute() and Path(path).is_dir():
            return Path(path)
    raise StoreFailure("source-rejected", "Invalid literal local plugin source directory", "acquire")


def git_url(source):
    if not isinstance(source, str) or not source.strip() or any(ord(c) < 32 or ord(c) == 127 for c in source):
        raise StoreFailure("source-rejected", "Missing or invalid plugin source URL", "acquire")
    source = source.strip()
    if "://" in source:
        try:
            url = urlsplit(source)
            if url.scheme in ("https", "http", "ssh", "git", "git+ssh", "ssh+git") and url.hostname and url.path:
                return source
        except ValueError as error:
            raise StoreFailure("source-rejected", str(error), "acquire") from error
    elif not source.startswith("-"):
        if Path(source).is_dir():
            return str(Path(source).absolute())
        if re.fullmatch(r"(?:[^\s/@:]+@)?(?:[^\s/:]+|\[[0-9a-fA-F:]+\]):[^:].*", source):
            return source
    raise StoreFailure("source-rejected", "Unsupported plugin source URL", "acquire")


def validate_snapshot(value):
    if isinstance(value, dict):
        if value.get("kind") == "local" and set(value) == {"kind", "path"}:
            local_path(value["path"])
            return value
        if value.get("kind") == "git" and set(value) == {"kind", "url", "commit"} and isinstance(value["commit"], str) and OID.fullmatch(value["commit"]):
            return dict(value, url=git_url(value["url"]))
    raise StoreFailure("source-rejected", "Invalid source descriptor", "acquire")


def cache_root():
    override = os.environ.get("XDG_CACHE_HOME")
    parent = Path(override) if override and Path(override).is_absolute() else Path.home() / ".cache"
    return parent / "atmosphera" / "plugin-sources"


def clear_acquisitions(source):
    for scratch in source.glob(ACQUIRE_PREFIX + "*"):
        if scratch.is_symlink() or not scratch.is_dir():
            scratch.unlink()
        else:
            shutil.rmtree(scratch)


def replacement_backups(source):
    return [path for path in source.glob(PREVIOUS_PREFIX + "*") if OID.fullmatch(path.name[len(PREVIOUS_PREFIX):])]


def finish_replacement(backup):
    repo = backup.with_name(backup.name[len(PREVIOUS_PREFIX):])
    if repo.exists():
        shutil.rmtree(backup)
    else:
        backup.rename(repo)


def lock_cache(lock, mode):
    while True:
        check_cancelled()
        try:
            fcntl.flock(lock, mode | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            time.sleep(0.05)


@contextmanager
def locked_cache(url, *, read_only=False):
    root = cache_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = hashlib.sha256(url.encode()).hexdigest()
    with (root / (name + ".lock")).open("a") as lock:
        lock_cache(lock, fcntl.LOCK_SH if read_only else fcntl.LOCK_EX)
        source = root / name
        if not read_only:
            source.mkdir(mode=0o700, exist_ok=True)
        recover = not read_only or bool(replacement_backups(source))
        if recover:
            if read_only:
                fcntl.flock(lock, fcntl.LOCK_UN)
                lock_cache(lock, fcntl.LOCK_EX)
            # Do not sweep the abandoned new copy until a complete repo is
            # reachable again. Re-read backup names after taking the write lock.
            for backup in replacement_backups(source):
                finish_replacement(backup)
            clear_acquisitions(source)
        yield source


def cache_size(repo):
    return sum(path.stat().st_size for path in repo.rglob("*") if path.is_file())


def prune_cache(source, active, active_size=None):
    now = time.time()
    entries = sorted(((path.stat().st_mtime, path) for path in source.iterdir() if OID.fullmatch(path.name)), reverse=True)
    size = cache_size(active) if active_size is None else active_size
    count = 1
    for updated, path in entries:
        if path == active:
            continue
        size_on_disk = cache_size(path)
        if now - updated > CACHE_AGE or size + size_on_disk > CACHE_BYTES or count >= CACHE_REVISIONS:
            work = Path(tempfile.mkdtemp(dir=source, prefix=EVICT_PREFIX))
            path.rename(work / "retired")
            shutil.rmtree(work)
        else:
            count += 1
            size += size_on_disk


def retain_cache(source, active, active_size, eviction_failed):
    # Retirement is separate from acquisition and replacement recovery. A
    # previously detached revision may still be undeletable on the next call.
    try:
        for work in source.glob(EVICT_PREFIX + "*"):
            shutil.rmtree(work)
        prune_cache(source, active, active_size)
    except OSError as error:
        if eviction_failed is not None:
            eviction_failed(error)
        return False
    return True


def read_commit(repo, commit):
    if not repo.is_dir() or run_git("cat-file", "-t", commit, repo=repo).strip() != b"commit":
        raise SourceCacheError("Pinned commit is missing from the source cache")


def fetch_commit(repo, snapshot):
    commit, url = snapshot["commit"], snapshot["url"]
    run_git("init", "--bare", "--template=", "--object-format=" + ("sha1" if len(commit) == 40 else "sha256"), repo)
    run_git("fetch", "--progress", "--no-tags", "--no-write-fetch-head", "--depth=1", "--filter=blob:none",
            "--", url, commit + ":refs/heads/snapshot", repo=repo, source=url)
    read_commit(repo, commit)


def selected_blobs(repo, snapshot, entries):
    # The root attributes affect the checkout even though they do not belong to
    # any installed plugin. Nested attributes are already in its selected tree.
    objects = run_git("ls-tree", "-r", "-z", "--format=%(objecttype) %(objectname)%x09%(path)", snapshot["commit"], "--", *entries,
                       ".gitattributes", repo=repo)
    selected = set()
    for line in objects.split(b"\0"):
        meta, _, path = line.partition(b"\t")
        if meta.startswith(b"blob ") and not path.startswith(b".gitattributes/"):
            selected.add(meta[5:])
    return sorted(selected)


def missing_blobs(repo, blobs):
    if not blobs:
        return []
    found = run_git("cat-file", "--batch-check=%(objecttype)", repo=repo, data=b"\n".join(blobs) + b"\n").splitlines()
    if len(found) != len(blobs) or any(kind != b"blob" and kind != oid + b" missing" for oid, kind in zip(blobs, found)):
        raise SourceCacheError("Invalid selected object inventory")
    return [oid for oid, kind in zip(blobs, found) if kind != b"blob"]


def fetch_blobs(repo, url, missing):
    # These wants are objects from this commit's selected trees only.
    run_git("fetch", "--progress", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin",
            "--", url, repo=repo, source=url, data=b"\n".join(missing) + b"\n")
    if missing_blobs(repo, missing):
        raise SourceCacheError("Selected objects not present after fetch")


CATALOG_PATH = "registry.json"
# Match Linux's symbolic-link depth limit and bound total path-component work
# across branches of the walk, not just the currently active link chain.
CATALOG_LINK_DEPTH = 40
CATALOG_LINK_WORK = 4096


class CatalogBlobMissing(Exception):
    """A retained repo needs to be copied before acquiring catalog blobs."""


def catalog_blob(repo, snapshot, require_blob):
    """Follow links in the Git tree, never in the host filesystem."""
    directory = (b"040000", b"tree", None)
    remaining = CATALOG_LINK_WORK

    def walk(components, parent, links):
        nonlocal remaining
        entry = directory
        for component in components:
            if remaining == 0:
                raise StoreFailure("catalog-invalid", "Catalog link work limit exceeded")
            remaining -= 1
            if entry[1] != b"tree":
                raise StoreFailure("catalog-invalid", "Catalog link traverses a non-directory")
            if component in ("", "."):
                continue
            if component == "..":
                if not parent:
                    raise StoreFailure("catalog-invalid", "Catalog link leaves the pinned tree")
                parent = parent[:-1]
                continue
            if component == ".git":
                raise StoreFailure("catalog-invalid", "Invalid catalog link target")
            path = "/".join((*parent, component))
            record = run_git("ls-tree", "--full-tree", "-z", snapshot["commit"], "--", ":(literal)" + path, repo=repo)
            meta, _, name = record.partition(b"\t")
            if name != os.fsencode(path) + b"\0":
                raise StoreFailure("catalog-invalid", "Catalog path is missing from the pinned tree")
            mode, kind, oid = meta.split()
            if mode == b"120000":
                if path in links:
                    raise StoreFailure("catalog-invalid", "Catalog link cycle")
                if len(links) >= CATALOG_LINK_DEPTH:
                    raise StoreFailure("catalog-invalid", "Catalog link depth limit exceeded")
                require_blob(oid)
                destination = run_git("cat-file", "blob", oid, repo=repo)
                if not destination or destination.startswith(b"/") or b"\0" in destination:
                    raise StoreFailure("catalog-invalid", "Invalid or absolute catalog link target")
                parent, entry = walk(os.fsdecode(destination).split("/"), parent, links | {path})
            else:
                parent = (*parent, component)
                entry = mode, kind, oid
        return parent, entry

    _, (mode, kind, oid) = walk([CATALOG_PATH], (), set())
    if kind != b"blob" or mode not in (b"100644", b"100755"):
        raise StoreFailure("catalog-invalid", "Catalog must select a regular file in the pinned tree")
    require_blob(oid)
    return oid


def ensure_catalog_blob(repo, snapshot, *, acquire=False):
    def require_blob(oid):
        missing = missing_blobs(repo, [oid])
        if missing:
            if not acquire:
                raise CatalogBlobMissing
            fetch_blobs(repo, snapshot["url"], missing)

    return catalog_blob(repo, snapshot, require_blob)


def publish_repo(private, repo):
    check_cancelled()
    os.utime(private)
    if not repo.exists():
        private.rename(repo)
        return
    # Exchange two directories in one step. Even if this worker is stopped
    # here, the commit path refers to the old or new complete repository.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    at_fdcwd, rename_exchange = -100, 2
    if rename(at_fdcwd, os.fsencode(private), at_fdcwd, os.fsencode(repo), rename_exchange):
        number = ctypes.get_errno()
        if number not in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP):
            raise OSError(number, os.strerror(number), repo)
        # Same-source lock excludes all consumers while the canonical name
        # is vacant. The sibling survives even if the acquire scratch is lost.
        backup = repo.with_name(PREVIOUS_PREFIX + repo.name)
        repo.rename(backup)
        try:
            private.rename(repo)
        finally:
            finish_replacement(backup)


@contextmanager
def acquire_repo(repo, snapshot, entries, missing, *, copy_cached, eviction_failed, retain=True):
    with tempfile.TemporaryDirectory(dir=repo.parent, prefix=ACQUIRE_PREFIX) as work:
        private = Path(work) / "bare"
        if copy_cached:
            # Copy, never hardlink: Git owns every byte of this private repo,
            # including shallow, promisor, index and lock state.
            shutil.copytree(repo, private)
        else:
            fetch_commit(private, snapshot)
            if entries != (CATALOG_PATH,):
                missing = missing_blobs(private, selected_blobs(private, snapshot, entries))
        if entries == (CATALOG_PATH,):
            ensure_catalog_blob(private, snapshot, acquire=True)
        elif missing:
            fetch_blobs(private, snapshot["url"], missing)
        check_cancelled()
        size = cache_size(private) if retain else 0
        if retain and size <= CACHE_BYTES and retain_cache(repo.parent, repo, size, eviction_failed):
            publish_repo(private, repo)
            yield repo
        else:
            # The quota governs retention, not the selected payload. Never
            # replace an existing cached repo with an operation-private one.
            yield private


@contextmanager
def prepare_git(source, snapshot, entries, eviction_failed, *, require_retained=False):
    repo = source / snapshot["commit"]
    missing = None
    copy_cached = False
    if repo.exists():
        try:
            read_commit(repo, snapshot["commit"])
            if entries == (CATALOG_PATH,):
                ensure_catalog_blob(repo, snapshot)
                missing = []
            else:
                missing = missing_blobs(repo, selected_blobs(repo, snapshot, entries))
            copy_cached = True
        except CatalogBlobMissing:
            # Copy the known-good retained repo. Link traversal and network work
            # continue together on the private copy, without mutating the cache.
            copy_cached = True
        except SourceCacheError as error:
            print(f"source-cache: reacquiring damaged snapshot: {error}", file=sys.stderr)
    if missing == []:
        pruned = retain_cache(source, repo, None, eviction_failed)
        if pruned:
            os.utime(repo)
        # Maintenance failure does not unpublish a complete canonical pin.
        if pruned or require_retained:
            yield repo
            return
    with acquire_repo(repo, snapshot, entries, missing, copy_cached=copy_cached,
                      eviction_failed=eviction_failed, retain=missing != []) as acquired:
        if require_retained and acquired != repo:
            raise SourceCacheError("Catalog snapshot could not be retained; use catalog-source to read it in one operation")
        yield acquired


def discover_git(url):
    refs = run_git("ls-remote", "--exit-code", "--", url, "HEAD", source=url).split(b"\n")
    heads = [oid for oid, _, name in (line.partition(b"\t") for line in refs) if name == b"HEAD"]
    commit = os.fsdecode(heads[0]) if len(heads) == 1 else ""
    if not OID.fullmatch(commit):
        raise StoreFailure("source-rejected", "Source does not advertise a Git HEAD", "acquire")
    return {"kind": "git", "url": url, "commit": commit}


@contextmanager
def prepared_source(request, entries, eviction_failed=None, *, require_retained=False):
    """Pin a repo or literal source until the operation has read or staged it."""
    if isinstance(request, str) and request.startswith("file://"):
        local_path(request[7:])
        request = {"kind": "local", "path": request[7:]}
    if isinstance(request, dict) and request["kind"] == "local":
        yield request, None
        return
    url = request["url"] if isinstance(request, dict) else git_url(request)
    # A concurrent prune cannot retire a repo while its consumer holds this
    # lock. No QML or worker process must remember to release an on-disk lease.
    with locked_cache(url) as source:
        snapshot = request if isinstance(request, dict) else discover_git(url)
        with prepare_git(source, snapshot, entries, eviction_failed, require_retained=require_retained) as repo:
            yield snapshot, repo


def resolve(source, eviction_failed=None):
    with prepared_source(source, (CATALOG_PATH,), eviction_failed, require_retained=True) as (snapshot, _):
        return snapshot


def read_pinned_catalog(snapshot, repo=None):
    if snapshot["kind"] == "local":
        with local_source_io():
            return (Path(snapshot["path"]) / CATALOG_PATH).read_bytes()

    def read(acquired):
        try:
            oid = ensure_catalog_blob(acquired, snapshot)
        except CatalogBlobMissing:
            raise SourceCacheError("Catalog blob is missing from the retained snapshot") from None
        return run_git("cat-file", "blob", oid, repo=acquired)

    if repo is not None:
        return read(repo)
    with locked_cache(snapshot["url"], read_only=True) as source:
        repo = source / snapshot["commit"]
        read_commit(repo, snapshot["commit"])
        return read(repo)


def checkout_regular_files(repo, commit, scratch, files):
    if not files:
        return
    with tempfile.TemporaryDirectory(dir=scratch) as index_dir:
        checkout = (scratch, commit, Path(index_dir) / "index")
        records = b"".join(mode + b" " + oid + b"\t" + name + b"\0" for name, mode, oid in files)
        run_git("update-index", "-z", "--index-info", repo=repo, data=records, checkout=checkout)
        paths = b"".join(name + b"\0" for name, _, _ in files)
        run_git("checkout-index", f"--prefix={scratch}/", "-z", "--stdin", repo=repo, data=paths, checkout=checkout)


def validate_extracted_links(boundary, links):
    for target, _ in links:
        check_cancelled()
        try:
            contained = target.resolve().is_relative_to(boundary)
        except RuntimeError as error:
            raise StoreFailure("payload-invalid", f"Could not resolve source resource symlink: {target.relative_to(boundary)}") from error
        if not contained:
            raise StoreFailure("payload-invalid", f"Source resource symlink escapes its payload: {target.relative_to(boundary)}")


def extract_entry(repo, commit, entry, scratch):
    failure = "payload-invalid"
    tree = run_git("ls-tree", "-r", "-z", commit, "--", entry, repo=repo)
    if not tree:
        raise StoreFailure(failure, f"{entry} is not in the source snapshot")
    files, links = [], []
    for record in tree[:-1].split(b"\0"):
        meta, _, name = record.partition(b"\t")
        mode, kind, oid = meta.split()
        parts = os.fsdecode(name).split("/")
        if parts[0] != entry or any(part in ("", ".", "..", ".git") for part in parts):
            raise StoreFailure(failure, "Invalid source tree path")
        target = scratch.joinpath(*parts)
        if kind == b"commit":  # Match an uninitialized submodule checkout.
            target.mkdir(parents=True)
            continue
        if kind != b"blob" or mode not in (b"100644", b"100755", b"120000"):
            raise StoreFailure(failure, "Invalid source tree entry")
        if mode == b"120000":
            links.append((target, oid))
        else:
            files.append((name, mode, oid))
    checkout_regular_files(repo, commit, scratch, files)
    if not links:
        return
    # Handle links separately from checkout so regular files are never written
    # through links, and the store rather than Git owns payload containment.
    boundary = scratch / entry
    for target, _ in links:
        target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=scratch) as contents:
        run_git("cat-file", "--batch", repo=repo, output=contents, data=b"\n".join(oid for _, oid in links) + b"\n")
        contents.seek(0)
        for target, oid in links:
            fields = contents.readline().split()
            if len(fields) != 3 or fields[:2] != [oid, b"blob"]:
                raise SourceCacheError("Selected blob missing from prepared snapshot")
            count = int(fields[2])
            link = os.fsdecode(contents.read(count))
            if target == boundary or not link or "\0" in link or os.path.isabs(link):
                raise StoreFailure(failure, f"Source resource symlink escapes its payload: {target.relative_to(scratch)}")
            target.symlink_to(link)
            if contents.read(1) != b"\n":
                raise SourceCacheError("Invalid blob delimiter in prepared snapshot")
    # Only now does resolution see the same topology that staging will copy.
    validate_extracted_links(boundary, links)


@contextmanager
def materialized(snapshot, entry, scratch_root=None, *, repo=None):
    if snapshot["kind"] == "local":
        yield Path(snapshot["path"]) / entry
        return
    with tempfile.TemporaryDirectory(dir=scratch_root, prefix=".plugin-source-") as scratch:
        if repo is None:
            with locked_cache(snapshot["url"], read_only=True) as source:
                cached = source / snapshot["commit"]
                read_commit(cached, snapshot["commit"])
                if missing_blobs(cached, selected_blobs(cached, snapshot, (entry,))):
                    raise SourceCacheError("Payload blobs are not retained for offline staging; use stage-source to acquire them")
                extract_entry(cached, snapshot["commit"], entry, Path(scratch))
        else:
            extract_entry(repo, snapshot["commit"], entry, Path(scratch))
        yield Path(scratch) / entry
