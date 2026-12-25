#!/usr/bin/env python3
"""Drive source-qualified plugin identity through real shell IPC in niri."""

import argparse
from contextlib import contextmanager
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from unittest.mock import patch

from fixture_profile import without_shell_overrides
from qml_probe import inject_probe, probe_owner_path
from workspace_guard import check_execution_paths


PLUGIN = "niri-windows-map"


def catalog(path, name):
    payload = path / PLUGIN
    payload.mkdir(parents=True)
    manifest = dict(id=PLUGIN, name=name, version="1.0.0", author="Fixture",
                    description="Duplicate plugin fixture", entryPoints={}, dependencies=dict(plugins=[]))
    (payload / "manifest.json").write_text(json.dumps(manifest))
    (path / "registry.json").write_text(json.dumps({"plugins": [manifest]}))
    return "file://" + str(path)


class Probe:
    def __init__(self, work, source):
        self.shell = work / "shell"
        self.log = work / "shell.log"
        self.errors = []
        shutil.copytree(source, self.shell, ignore=shutil.ignore_patterns(".git", ".direnv", ".envrc", "__pycache__"))
        owner = probe_owner_path(self.shell)
        shutil.copyfile(source / "Scripts/dev/fixtures/plugin-catalog-identity.qml", self.shell / "CatalogProbe.qml")
        owner.write_text(inject_probe(owner.read_text(), "  CatalogProbe {}"))
        socket = next(Path(os.environ["XDG_RUNTIME_DIR"]).glob("niri.wayland-*.sock"))
        self.env = dict(without_shell_overrides(), QT_QPA_PLATFORM="wayland", NIRI_SOCKET=str(socket),
                        WAYLAND_DISPLAY=re.match(r"niri\.(wayland-\d+)\.", socket.name)[1],
                        **{f"XDG_{name.upper()}_HOME": str(work / name) for name in ("config", "state", "cache", "data")})
        config = work / "config/atmosphera"
        config.mkdir(parents=True)
        (config / "plugins.json").write_text(json.dumps({"version": 6, "sources": [], "states": {}}))

    def ipc(self, *args):
        return subprocess.check_output(["qs", "ipc", "-p", str(self.shell / "shell.qml"), "call", *args],
                                       env=self.env, text=True, stderr=subprocess.DEVNULL, timeout=4).strip()

    def snapshot(self):
        return json.loads(self.ipc("catalogProbe", "snapshot"))

    def check(self, name, condition, detail=None):
        print("PASS" if condition else "FAIL", name, json.dumps(detail), flush=True)
        if not condition:
            self.errors.append(name)
        return condition

    def wait(self, name, predicate, seconds=6, required=False):
        deadline = time.monotonic() + seconds
        state = None
        while time.monotonic() < deadline and self.proc.poll() is None:
            try:
                state = self.snapshot()
                if predicate(state):
                    return self.check(name, True)
            except (subprocess.SubprocessError, json.JSONDecodeError):
                pass
            time.sleep(0.12)
        self.check(name, False, state)
        if required:
            raise RuntimeError(name)
        return False

    def stop(self):
        if self.proc.poll() is None:
            try:
                self.ipc("catalogProbe", "quit")
                self.proc.wait(timeout=10)
            except (OSError, subprocess.SubprocessError) as error:
                print(f"Probe quit failed; requesting Quickshell IPC exit for PID {self.proc.pid}: {error}", flush=True)
                if self.proc.poll() is None:
                    try:
                        subprocess.run(["qs", "kill", "--pid", str(self.proc.pid)], env=self.env,
                                       check=True, timeout=4)
                    except (OSError, subprocess.SubprocessError) as fallback_error:
                        print(f"Quickshell IPC exit failed: {fallback_error}", flush=True)
                    # Reap independently of the IPC client's result. If the shell
                    # is unresponsive, timeout and report its owned PID.
                    try:
                        self.proc.wait(timeout=10)
                    except subprocess.TimeoutExpired as timeout:
                        raise RuntimeError(f"Private shell PID {self.proc.pid} did not exit") from timeout
        if self.proc.returncode != 0:
            raise RuntimeError(f"Private shell PID {self.proc.pid} exited with {self.proc.returncode}")

    @contextmanager
    def running(self):
        with self.log.open("w") as log:
            self.proc = subprocess.Popen(["qs", "-n", "-p", str(self.shell / "shell.qml"), "--no-color"],
                                         env=self.env, stdout=log, stderr=subprocess.STDOUT)
            try:
                self.wait("private shell ready", lambda state: state["ready"] and not state["fetching"], 35, True)
                yield
            finally:
                self.stop()

    def run(self, urls):
        key_a, key_b = [hashlib.sha256(url.encode()).hexdigest()[:6] + ":" + PLUGIN for url in urls]
        with self.running():
            self.check("legacy table rejects incomplete picker row",
                       self.ipc("catalogProbe", "tableRejectsMalformed") == "true")
            for index, url in enumerate(urls):
                self.ipc("catalogProbe", "addSource", str(index), url)
            self.ipc("catalogProbe", "refresh")
            self.wait("catalog has both sources", lambda state: not state["fetching"] and
                      {row["source"] for row in state["catalog"] if row["id"] == PLUGIN} == set(urls), required=True)
            rows = json.loads(self.ipc("plugin", "list"))
            self.check("available choices are qualified", {row["id"] for row in rows if row["id"].endswith(PLUGIN)} == {key_a, key_b}, rows)
            reply = self.ipc("plugin", "install", key_a)
            self.check("qualified available install accepted", reply.startswith("installing (async):"), reply)
            if not reply.startswith("installing (async):"):
                self.ipc("catalogProbe", "fixtureInstall", urls[0])
            self.wait("only selected catalog row becomes downloaded", lambda state: {
                row["source"]: row["downloaded"] for row in state["catalog"] if row["id"] == PLUGIN
            } == {urls[0]: True, urls[1]: False})
            rows = json.loads(self.ipc("plugin", "list"))
            self.check("installed copy does not hide another source", {row["id"]: row["downloaded"] for row in rows
                       if row["id"].endswith(PLUGIN)} == {key_a: True, key_b: False}, rows)
            reply = self.ipc("plugin", "enable", PLUGIN)
            self.check("bare alias refuses ambiguity before enabling", "ambiguous" in reply and key_a in reply and key_b in reply, reply)
            self.ipc("catalogProbe", "removeSource", urls[1])
            self.wait("removed source disappears without UI refresh", lambda state: not state["fetching"] and
                      {row["source"] for row in state["catalog"] if row["id"] == PLUGIN} == {urls[0]})
            self.ipc("catalogProbe", "addSource", "other", urls[1])
            self.ipc("catalogProbe", "refresh")
            self.wait("other source ready", lambda state: not state["fetching"] and
                      {row["source"] for row in state["catalog"] if row["id"] == PLUGIN} == set(urls), required=True)
            self.ipc("catalogProbe", "fixtureInstall", urls[1])
            self.wait("both independently installed", lambda state: all(
                row["downloaded"] for row in state["catalog"] if row["id"] == PLUGIN), required=True)
            expected = f"ambiguous plugin ID: {PLUGIN} (use {', '.join(sorted((key_a, key_b)))})"
            cli = subprocess.run([str(self.shell / "Scripts/bash/atmosphera"), "ipc", "niriWindowsMap", "toggle"],
                                 env=self.env, text=True, capture_output=True, timeout=10)
            self.check("legacy CLI refuses ambiguous alias", cli.returncode == 0 and cli.stdout.strip() == expected, cli.stdout + cli.stderr)
            before = self.log.stat().st_size
            handled = self.ipc("catalogProbe", "legacyCorner")
            self.check("legacy hot-corner refuses the same alias", handled == "true" and expected in
                       self.log.read_bytes()[before:].decode(), handled)

    def late_reply(self, delayed, current):
        fifo = Path(delayed[7:]) / "registry.json"
        data = fifo.read_bytes()
        fifo.unlink()
        os.mkfifo(fifo)
        with self.running():
            self.ipc("catalogProbe", "addSource", "delayed", delayed)
            self.ipc("catalogProbe", "refresh")
            # Pair with the real local catalog reader, but hold the data until
            # the source snapshot is obsolete. Nonblocking open bounds setup.
            deadline = time.monotonic() + 5
            while True:
                try:
                    writer = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
                    break
                except OSError as error:
                    if error.errno != errno.ENXIO or time.monotonic() > deadline:
                        raise
                    time.sleep(0.1)
            with os.fdopen(writer, "wb") as stream:
                self.ipc("catalogProbe", "removeSource", delayed)
                self.ipc("catalogProbe", "addSource", "current", current)
                self.ipc("catalogProbe", "manualRefresh")
                stream.write(data)
            self.wait("obsolete reply cannot publish or complete the manual check",
                       lambda state: not state["fetching"] and state["manual"] is not None and
                       {row["source"] for row in state["catalog"] if row["id"] == PLUGIN} == {current})

    def available_refresh(self, url):
        with self.running():
            self.ipc("catalogProbe", "observeAvailableRefresh", url)
            self.wait("open Available tab observed catalog publication",
                      lambda state: state["availableRefreshStarts"] is not None, required=True)
            self.check("catalog publication does not start a second refresh from Available",
                       self.snapshot()["availableRefreshStarts"] == 1, self.snapshot())

    def local_install(self, urls):
        sourced = {hashlib.sha256(url.encode()).hexdigest()[:6] + ":" + PLUGIN for url in urls}
        selector = "local:" + PLUGIN
        installs = Path(self.env["XDG_CONFIG_HOME"]) / "atmosphera/plugins"
        store = ["python3", "-B", str(self.shell / "Scripts/python/plugin-install-store.py")]
        snapshot = subprocess.check_output([*store, "resolve", str(installs), urls[0]], text=True, timeout=10)
        staged = subprocess.run([*store, "stage", str(installs), PLUGIN, json.dumps(json.loads(snapshot)["value"])], check=True,
                                capture_output=True, text=True, timeout=10)
        version = json.loads(staged.stdout)["value"]["version"]
        subprocess.run([*store, "activate", str(installs), PLUGIN, version, ""], check=True,
                       capture_output=True, timeout=10)

        def selected(key):
            receipt = installs / key / ".versions.json"
            return json.loads(receipt.read_text())["active"] if receipt.is_file() else None

        def listed():
            return {row["id"] for row in json.loads(self.ipc("plugin", "list"))
                    if row["downloaded"] and row["id"].endswith(PLUGIN)}

        with self.running():
            reply = self.ipc("plugin", "install", PLUGIN)
            self.check("unique bare ID still finds local install", reply.startswith("already installed:"), reply)
            for index, url in enumerate(urls):
                self.ipc("catalogProbe", "addSource", str(index), url)
            self.ipc("catalogProbe", "refresh")
            self.wait("local fixture catalogs ready", lambda state: not state["fetching"] and
                      {row["source"] for row in state["catalog"] if row["id"] == PLUGIN} == set(urls), required=True)
            for url in urls:
                self.ipc("catalogProbe", "fixtureInstall", url)
            self.wait("local fixture sourced copies installed", lambda state: {
                row["source"] for row in state["catalog"] if row["id"] == PLUGIN and row["downloaded"]
            } == set(urls), required=True)
            actual = listed()
            self.check("listing includes an exact selector for each install", actual == sourced | {selector}, sorted(actual))
            reply = self.ipc("plugin", "uninstall", PLUGIN)
            expected = f"ambiguous plugin ID: {PLUGIN} (use {', '.join(sorted(sourced | {selector}))})"
            self.check("ambiguity lists only usable selectors", reply == expected, reply)
            reply = self.ipc("plugin", "uninstall", selector)
            self.check("exact local uninstall accepted", reply.startswith("uninstalling (async):"), reply)
            deadline = time.monotonic() + 6
            actual = listed()
            while (selected(PLUGIN) is not None or actual != sourced) and time.monotonic() < deadline:
                time.sleep(0.12)
                actual = listed()
            self.check("only local install was removed", selected(PLUGIN) is None and actual == sourced and
                       all(selected(key) == version for key in sourced), sorted(actual))

    def failed_quit_endpoint(self):
        ipc = self.ipc

        def missing_quit(*args):
            if args == ("catalogProbe", "quit"):
                return ipc("catalogProbe", "missingQuit")
            return ipc(*args)

        try:
            with patch.object(self, "ipc", side_effect=missing_quit) as modified, self.running():
                pass
        except subprocess.SubprocessError as error:
            self.check("failed quit endpoint still reaps child", False, str(error))
        else:
            self.check("failed quit endpoint still reaps child", self.proc.returncode == 0 and
                       ("catalogProbe", "quit") in [call.args for call in modified.call_args_list], self.proc.returncode)
        finally:
            # Keep the negative control safe when run against the old driver.
            if self.proc.poll() is None:
                subprocess.run(["qs", "kill", "--pid", str(self.proc.pid)], env=self.env, check=True, timeout=4)
                self.proc.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    work = parser.parse_args().workspace.resolve()
    source = Path(__file__).resolve().parents[2]
    check_execution_paths(parser, work, source=source)
    work.mkdir(parents=True)
    urls = [catalog(work / name, name) for name in ("first 'source'", "second source")]
    failures = []
    for direction, order in (("forward", urls), ("reverse", urls[::-1])):
        probe = Probe(work / direction, source)
        probe.run(order)
        failures.extend(probe.errors)
    local = Probe(work / "local", source)
    local.local_install(urls)
    failures.extend(local.errors)
    late = Probe(work / "late", source)
    late.late_reply(*urls)
    failures.extend(late.errors)
    available = Probe(work / "available", source)
    available.available_refresh(urls[1])
    failures.extend(available.errors)
    cleanup = Probe(work / "cleanup", source)
    cleanup.failed_quit_endpoint()
    failures.extend(cleanup.errors)
    print("Failures:", len(failures), ", ".join(failures), flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
