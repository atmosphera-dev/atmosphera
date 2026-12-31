"""Disk fixtures/assertions for the real chooser FileOperations unit cases.

This module never performs the operation under test. QML invokes the chooser;
Python independently observes exact names, contents, links and trash metadata.
"""
import configparser
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import threading
import time
from urllib.parse import unquote_to_bytes


CASES = (
    *(f"invalid-{number}" for number in range(5)),
    "create", "rename-no-clobber", "rename-no-clobber-link",
    "rename-literal-name", "rename-directory", "missing", "too-long", "permission",
    "delete-changed-identity", "delete-tree-no-follow", "delete-link-not-target",
    "delete-keeps-mount-inside", "delete-keeps-mount-itself",
    "delete-mount-touches-nothing", "delete-beside-mount",
    "trash-literal", "trash-collision", "trash-recoverable-bytes",
    "trash-freedesktop-metadata", "trash-link-not-target",
    "partial-result", "no-delete-without-snapshot",
    "invalid-utf8-rename", "invalid-utf8-trash", "invalid-utf8-delete",
    "replaced-folder",
)
LITERAL = "r\u00e9sum\u00e9 #%?.txt"


def publish_reply(path, result):
    pending = path.with_name(path.name + ".writing")
    pending.write_text(json.dumps(result))
    pending.replace(path)


@contextmanager
def operation_mounts(base, root):
    from filechooser_read_gate import FolderReadGate
    with ExitStack() as cleanup:
        for case in ("delete-keeps-mount-inside", "delete-keeps-mount-itself",
                     "delete-mount-touches-nothing", "delete-beside-mount"):
            target = root / case / ("direct" if case.endswith("itself") else "holds a drive/my \\ drive")
            gate = FolderReadGate(base / case, mount=target)
            cleanup.callback(gate.close)
            (gate.backing / "kept").write_bytes(b"mounted bytes")
            gate.start()
        gate = FolderReadGate(base / "partial-result", mount=root / "partial-result", mutations=True)
        cleanup.callback(gate.close)
        for path in gate.mount.iterdir():
            path.rename(gate.backing / path.name)
        gate.start()
        control = gate.base / "control"
        control.mkdir()
        stop = threading.Event()
        controller = threading.Thread(target=serve_partial, args=(gate, control, stop))
        controller.start()
        cleanup.callback(stop_partial, stop, controller)
        replaced = FolderReadGate(base / "replaced-folder", mount=root / "replaced-folder", mutations=True)
        cleanup.callback(replaced.close)
        for path in replaced.mount.iterdir():
            path.rename(replaced.backing / path.name)
        replaced.start()
        control = replaced.base / "control"
        control.mkdir()
        stop = threading.Event()
        controller = threading.Thread(target=serve_partial, args=(replaced, control, stop, True))
        controller.start()
        cleanup.callback(stop_partial, stop, controller)
        yield


def serve_partial(gate, control, stop, replaced=False):
    key = None
    while not stop.wait(0.02):
        for action in ("hold", "replace", "finish"):
            request, done = control / (action + ".request"), control / (action + ".done")
            if not request.exists() or done.exists():
                continue
            try:
                if action == "hold":
                    key = gate.hold_mutation("unlink", gate.mount / ("shown/partial/held" if replaced else "partial/held"))
                elif action == "replace":
                    assert replaced
                    gate.mutation_held(key)
                    (gate.backing / "shown").rename(gate.backing / "saved")
                    (gate.backing / "shown").write_bytes(b"replacement file")
                else:
                    gate.mutation_held(key)
                    # Only now has remove completed its whole-batch preflight.
                    # The held nested unlink locks partial, not this parent.
                    if replaced:
                        gate.command("release " + key)
                        gate.wait(lambda: any(line.startswith("finished-mutation " + key + " ")
                                              for line in gate.lines()), "failed unlink after replacement")
                    else:
                        (gate.mount / "vanishing").rmdir()
                        gate.release_mutation(key)
                result = {"ok": True}
            except Exception as error:
                result = {"ok": False, "error": repr(error)}
            publish_reply(done, result)


def stop_partial(stop, controller):
    stop.set()
    controller.join(timeout=25)
    assert not controller.is_alive(), "partial-result controller did not end"


def partial_control(root, action, case="partial-result"):
    control = Path(root).with_name(Path(root).name + "-gates") / case / "control"
    (control / (action + ".request")).touch()
    done = control / (action + ".done")
    deadline = time.monotonic() + 20
    while not done.exists():
        assert time.monotonic() < deadline, "partial-result control did not answer: " + action
        time.sleep(0.02)
    result = json.loads(done.read_text())
    assert result["ok"], result


def raw_path(folder):
    return os.fsencode(folder) + b"/invalid\xff.txt"


def snapshot(folder):
    result = {}
    for name in os.listdir(os.fsencode(folder)):
        path = os.fsencode(folder) + b"/" + name
        if os.path.islink(path):
            value = ["link", os.readlink(path).hex()]
        elif os.path.isdir(path):
            value = ["folder", snapshot(path)]
        else:
            with open(path, "rb") as stream:
                value = ["file", stream.read().hex()]
        result[name.hex()] = value
    return result


def prepare(root):
    root = Path(root)
    for case in CASES:
        folder = root / case
        (folder / "directory").mkdir(parents=True)
        (folder / "directory/child").write_bytes(b"directory bytes")
        (folder / "source").write_bytes(b"original bytes")
        (folder / "target").write_bytes(b"target bytes")
        (folder / "broken").symlink_to("absent")
        outside = root / ("outside-" + case)
        outside.mkdir()
        (outside / "kept").write_bytes(b"not deleted")
        (folder / "directory/link").symlink_to(outside, target_is_directory=True)
        (folder / "outside-link").symlink_to(outside, target_is_directory=True)
        (folder / "link-to-keep").symlink_to(outside / "kept")
        (folder / LITERAL).write_bytes(b"original trash bytes")
        if case == "rename-literal-name":
            (folder / LITERAL).unlink()
        if case == "partial-result":
            (folder / "partial").mkdir()
            (folder / "partial/held").write_bytes(b"partial success")
        else:
            (folder / "partial").write_bytes(b"partial success")
        if case == "partial-result":
            (folder / "vanishing").mkdir()
        else:
            (folder / "vanishing").write_bytes(b"vanishing bytes")
        (folder / "invalid\ufffd.txt").write_bytes(b"literal replacement bytes")
        with open(raw_path(folder), "wb") as stream:
            stream.write(b"invalid utf8 bytes")
        (folder / "holds a drive/my \\ drive").mkdir(parents=True)
        (folder / "holds a drive/own").write_bytes(b"not deleted either")
        (folder / "direct").mkdir()
        (folder / "beside").mkdir()
        (folder / "beside/kept").write_bytes(b"beside bytes")
        if case == "replaced-folder":
            (folder / "shown/partial").mkdir(parents=True)
            (folder / "shown/partial/held").write_bytes(b"kept after failed unlink")
            (folder / "shown/source").write_bytes(b"selected preview")
        (root / (case + ".before.json")).write_text(json.dumps(snapshot(folder)))


def mutate(root, case, action):
    folder = Path(root) / case
    if action == "replace":
        (folder / "target").rename(folder / "old-target")
        (folder / "target").write_bytes(b"replacement bytes")
    elif action == "missing":
        (folder / "source").unlink()
    elif action == "deny":
        folder.chmod(0o555)
    elif action == "restore":
        folder.chmod(0o755)
    elif action == "second-trash":
        (folder / LITERAL).write_bytes(b"second trash bytes")
    elif action == "replace-folder":
        partial_control(root, "replace", case)
    elif action in ("hold", "finish"):
        partial_control(root, action, case)
    else:
        raise AssertionError(action)


def trash_records(data):
    trash = Path(data) / "Trash"
    records = []
    for info in (trash / "info").glob("*.trashinfo"):
        config = configparser.ConfigParser(interpolation=None)
        config.read(info)
        values = config["Trash Info"]
        records.append((unquote_to_bytes(values["Path"]), values["DeletionDate"],
                        trash / "files" / info.name.removesuffix(".trashinfo")))
    return records


def verify(root, case, data):
    folder = Path(root) / case
    outside = Path(root) / ("outside-" + case)
    assert (outside / "kept").read_bytes() == b"not deleted"
    if case.startswith("invalid-") and not case.startswith("invalid-utf8-"):
        assert (folder / "source").read_bytes() == b"original bytes"
        assert not (Path(root) / "escape").exists()
        assert not (folder / "escape").exists()
        assert snapshot(folder) == json.loads((Path(root) / (case + ".before.json")).read_text())
    elif case == "create":
        assert (folder / "created").is_dir()
    elif case in ("rename-no-clobber", "rename-no-clobber-link"):
        assert (folder / "source").read_bytes() == b"original bytes"
        assert (folder / "target").read_bytes() == b"target bytes"
        assert (folder / "broken").is_symlink()
        assert os.readlink(os.fsencode(folder / "broken")) == b"absent"
    elif case == "rename-literal-name":
        assert not (folder / "source").exists()
        assert (folder / LITERAL).read_bytes() == b"original bytes"
    elif case == "rename-directory":
        assert not (folder / "directory").exists()
        assert (folder / "renamed directory/child").read_bytes() == b"directory bytes"
        assert (folder / "renamed directory/link").is_symlink()
        assert os.readlink(folder / "renamed directory/link") == str(outside)
    elif case == "missing":
        assert not (folder / "source").exists() and not (folder / "new").exists()
    elif case == "too-long":
        assert snapshot(folder) == json.loads((Path(root) / (case + ".before.json")).read_text())
    elif case == "permission":
        try:
            assert not (folder / "denied").exists()
            assert (folder / "source").read_bytes() == b"original bytes"
            assert snapshot(folder) == json.loads((Path(root) / (case + ".before.json")).read_text())
        finally:
            folder.chmod(0o755)
    elif case == "delete-changed-identity":
        assert (folder / "target").read_bytes() == b"replacement bytes"
        assert (folder / "old-target").read_bytes() == b"target bytes"
    elif case == "delete-tree-no-follow":
        assert not (folder / "directory").exists()
    elif case == "delete-link-not-target":
        assert not os.path.lexists(folder / "outside-link")
    elif case.startswith("delete-keeps-mount-") or case == "delete-mount-touches-nothing":
        assert (folder / "holds a drive/own").read_bytes() == b"not deleted either"
        assert (folder / "beside/kept").read_bytes() == b"beside bytes"
        assert (folder / "direct").is_dir()
        assert (folder / "holds a drive/my \\ drive").is_dir()
        mount = folder / ("direct" if case.endswith("itself") else "holds a drive/my \\ drive")
        assert os.path.ismount(mount)
        assert (mount / "kept").read_bytes() == b"mounted bytes"
    elif case == "delete-beside-mount":
        assert not (folder / "beside").exists()
        assert (folder / "holds a drive/own").read_bytes() == b"not deleted either"
        assert (folder / "holds a drive/my \\ drive").is_dir()
        assert os.path.ismount(folder / "holds a drive/my \\ drive")
        assert (folder / "holds a drive/my \\ drive/kept").read_bytes() == b"mounted bytes"
    elif case == "partial-result":
        assert not (folder / "partial").exists()
        assert not (folder / "vanishing").exists()
        assert (folder / "source").read_bytes() == b"original bytes"
    elif case == "replaced-folder":
        assert (folder / "shown").read_bytes() == b"replacement file"
        assert (folder / "saved/partial/held").read_bytes() == b"kept after failed unlink"
        assert (folder / "saved/source").read_bytes() == b"selected preview"
    elif case.startswith("trash-"):
        records = trash_records(data)
        if case == "trash-link-not-target":
            matching = [path for original, _, path in records if original == os.fsencode(folder / "link-to-keep")]
            assert len(matching) == 1 and matching[0].is_symlink()
            assert os.readlink(matching[0]) == str(outside / "kept")
            assert not os.path.lexists(folder / "link-to-keep")
        else:
            matching = [(stamp, path) for original, stamp, path in records if original == os.fsencode(folder / LITERAL)]
            count = 1 if case == "trash-literal" else 2
            assert len(matching) == count
            assert sorted(path.read_bytes() for _, path in matching) == (
                [b"original trash bytes"] if count == 1 else [b"original trash bytes", b"second trash bytes"])
            assert all("T" in stamp for stamp, _ in matching)
            assert not (folder / LITERAL).exists()
    elif case == "no-delete-without-snapshot":
        assert (folder / "target").read_bytes() == b"target bytes"
    elif case.startswith("invalid-utf8-"):
        assert (folder / "invalid\ufffd.txt").read_bytes() == b"literal replacement bytes"
        assert not os.path.lexists(raw_path(folder))
        if case.endswith("rename"):
            assert (folder / "renamed-raw #%?.txt").read_bytes() == b"invalid utf8 bytes"
        elif case.endswith("trash"):
            matching = [path for original, _, path in trash_records(data) if original == raw_path(folder)]
            assert len(matching) == 1 and matching[0].read_bytes() == b"invalid utf8 bytes"
    else:
        raise AssertionError(case)
