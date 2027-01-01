#!/usr/bin/env python3
"""Unit checks for DevMode paths, override bookkeeping and startup decisions."""

import contextlib
import errno
import io
import json
import os
from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import Mock, call, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from src.devmode import controller, launcher, overlay, paths, state, successor
from src.devmode.controller import parse_args


class Fixture(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.paths = paths.devmode_paths({
            "ATMOSPHERA_STATE_DIR": str(self.root / "state"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_RUNTIME_DIR": str(self.root / "runtime"),
        })
        self.lower = self.root / "prefix/quickshell/atmosphera"
        self.lower.mkdir(parents=True)
        self.upper = self.paths.upper
        self.upper.mkdir(parents=True)
        (self.lower / "shell.qml").write_text("before\n")


class PathTests(Fixture):
    def test_xdg_selection_and_runtime_fallback(self):
        self.assertEqual(self.paths.state_dir, self.root / "state/devmode")
        self.assertEqual(self.paths.upper, self.root / "data/atmosphera/devmode/upper")
        self.assertEqual(self.paths.lock_file, self.root / "runtime/atmosphera/devmode/lock")
        self.assertEqual(self.paths.op_lock_file, self.paths.lock_file.with_name("op.lock"))
        self.assertEqual(self.paths.supervisor_file, self.paths.runtime_dir / "supervisor.json")
        self.assertEqual(paths.devmode_paths({"XDG_STATE_HOME": str(self.root)}).runtime_dir,
                         self.root / "atmosphera/devmode/runtime")
        self.assertEqual(paths.devmode_paths({"HOME": str(self.root)}).root,
                         self.root / ".local/share/atmosphera/devmode")

    def test_system_resolution_does_not_canonicalize_installed_alias(self):
        prefix = self.root / "alias"
        prefix.symlink_to(self.root / "prefix", target_is_directory=True)
        env = {"XDG_CONFIG_DIRS": f"{self.root / 'missing'}:{prefix}"}
        expected = prefix / "quickshell/atmosphera"
        self.assertEqual(paths.resolve_system_shell_dir(env), expected)
        env["ATMOSPHERA_SYSTEM_SHELL_DIR"] = str(self.lower)
        self.assertEqual(paths.resolve_system_shell_dir(env), self.lower)
        self.assertEqual(paths.resolve_system_shell_dir({"XDG_CONFIG_DIRS": str(self.root)}, self.lower),
                         self.lower)

    def test_nix_modes_are_rejected(self):
        self.assertEqual(paths.check_lower_writable_for_overlay(self.lower), (True, ""))
        (self.lower / "shell.qml").chmod(0o444)
        writable, reason = paths.check_lower_writable_for_overlay(self.lower)
        self.assertFalse(writable)
        self.assertIn("0444/0555", reason)

    def test_version_read(self):
        self.assertEqual(paths.read_version_file(self.lower), "")
        (self.lower / "VERSION").write_text("0.15.5\n")
        self.assertEqual(paths.read_version_file(self.lower), "0.15.5")


class SuccessorTests(Fixture):
    def setUp(self):
        super().setUp()
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "qs").write_text("#!/bin/sh\n")
        (tools / "qs").chmod(0o755)
        self.env = {"PATH": str(tools), "XDG_CONFIG_DIRS": f"{self.root / 'missing'}:{self.root / 'prefix'}",
                    "ATMOSPHERA_STATE_DIR": str(self.root / "state"), "XDG_DATA_HOME": str(self.root / "data"),
                    "XDG_RUNTIME_DIR": str(self.root / "runtime")}
        self.other = self.root / "other shell"
        self.other.mkdir()

    def resolve(self, target, **changes):
        return successor.resolve_successor(str(target), {**self.env, **changes})

    def test_the_installed_shell_is_managed_by_name_and_by_path(self):
        self.assertEqual(self.resolve("atmosphera"), ("managed", self.lower))
        self.assertEqual(self.resolve(self.lower), ("managed", self.lower))
        self.assertEqual(self.resolve(f"{self.lower}/"), ("managed", self.lower))

    def test_the_name_means_what_the_launcher_starts(self):
        (self.other / "shell.qml").write_text("")
        self.assertEqual(self.resolve("atmosphera", ATMOSPHERA_SYSTEM_SHELL_DIR=str(self.other)),
                         ("managed", self.other))
        self.assertEqual(self.resolve("atmosphera", XDG_CONFIG_DIRS=str(self.root / "missing")),
                         ("managed", paths.SOURCE_DIR))

    def test_another_directory_is_started_as_it_is(self):
        (self.other / "shell.qml").write_text("")
        self.assertEqual(self.resolve(self.other), ("direct", self.other))
        self.assertEqual(self.resolve(self.lower, XDG_CONFIG_DIRS=str(self.root)), ("direct", self.lower))

    def test_a_typed_path_names_the_folder_the_system_would_open(self):
        # From the link, ".." leads to elsewhere/, not back to the test's own folder.
        elsewhere = self.root / "elsewhere"
        for directory in (elsewhere / "deep", elsewhere / "shell", self.root / "shell"):
            directory.mkdir(parents=True)
        (elsewhere / "shell/shell.qml").write_text("")
        (self.root / "link").symlink_to(elsewhere / "deep", target_is_directory=True)
        typed = f"{self.root}/link/../shell"
        self.assertEqual(successor.typed_directory(typed), (elsewhere / "shell").resolve())
        self.assertEqual(self.resolve(typed), ("direct", (elsewhere / "shell").resolve()))
        ending = self.root / "shell\n"
        ending.mkdir()
        (ending / "shell.qml").write_text("")
        self.assertEqual(self.resolve(ending), ("direct", ending))

    def test_links_stay_in_a_path_without_dots(self):
        alias = self.root / "alias"
        alias.symlink_to(self.lower, target_is_directory=True)
        self.assertEqual(successor.typed_directory(alias), alias)
        with contextlib.chdir(self.root):
            self.assertEqual(successor.typed_directory("alias"), Path.cwd() / "alias")

    def test_the_installed_shell_is_known_by_its_path_only_if_that_opens_it(self):
        self.assertEqual(self.resolve(f"{self.lower}/../atmosphera"), ("managed", self.lower))
        away = self.root / "away/deep"
        away.mkdir(parents=True)
        (self.lower.parent / "link").symlink_to(away, target_is_directory=True)
        other = away.parent / "atmosphera"
        other.mkdir()
        (other / "shell.qml").write_text("")
        self.assertEqual(self.resolve(f"{self.lower.parent}/link/../atmosphera"), ("direct", other.resolve()))
        self.assertFalse(successor.names_installed_shell(self.lower, self.lower, None))

    def mounted_over(self, lower, pid=None):
        pid = os.getpid() if pid is None else pid
        state.save_mount_info(self.paths, {"pid": pid, "processStart": overlay.mount_process_start(os.getpid()),
                                           "lowerDir": str(lower)})

    def test_developer_mode_over_another_tree_refuses_the_installed_shell(self):
        (self.other / "shell.qml").write_text("")
        self.mounted_over(self.other)
        for target in ("atmosphera", self.lower):
            self.assertEqual(self.resolve(target), ("managed", self.lower), "Developer Mode is off")
        state.save_intent(self.paths, {**state.load_intent(self.paths), "enabled": True})
        for target in ("atmosphera", self.lower):
            with self.assertRaisesRegex(RuntimeError, "mounted over a different system shell"):
                self.resolve(target)
        self.assertEqual(self.resolve(self.other), ("direct", self.other), "it doesn't use the overlay")
        self.mounted_over(self.lower)
        self.assertEqual(self.resolve(self.lower), ("managed", self.lower))
        self.mounted_over(self.other, pid=0)
        self.assertEqual(self.resolve(self.lower), ("managed", self.lower), "that overlay has ended")

    def test_what_cannot_start_is_refused(self):
        with self.assertRaisesRegex(successor.SuccessorError, "No shell.qml in .*other shell"):
            self.resolve(self.other)
        (self.other / "shell.qml").mkdir()
        with self.assertRaisesRegex(successor.SuccessorError, "No shell.qml in .*other shell"):
            self.resolve(self.other)
        with patch.object(successor.shutil, "which", return_value="qs"), \
             patch.object(successor.os, "access", return_value=False), \
             self.assertRaisesRegex(successor.SuccessorError, "Cannot read"):
            self.resolve("atmosphera")
        for target in ("atmosphera", self.lower):
            with self.assertRaisesRegex(successor.SuccessorError, "qs .* not on PATH"):
                self.resolve(target, PATH=str(self.root))
        with patch.object(successor, "SOURCE_DIR", self.other), self.assertRaisesRegex(RuntimeError, "Could not locate"):
            self.resolve("atmosphera", XDG_CONFIG_DIRS=str(self.root))

    def test_command_line_reports_the_result_or_the_reason(self):
        for target, expected in ((self.lower, (0, f"managed {self.lower}.\n", "")),
                                 (self.other, (1, "", f"No shell.qml in {self.other}\n"))):
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, self.env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = successor.main([str(target)])
            self.assertEqual((code, out.getvalue(), err.getvalue()), expected)


class StateTests(Fixture):
    def test_atomic_records_and_defaults(self):
        intent = state.load_intent(self.paths)
        self.assertFalse(intent["enabled"])
        path = self.paths.intent_file
        state.save_intent(self.paths, {**intent, "enabled": True})
        self.assertTrue(state.load_intent(self.paths)["enabled"])
        self.assertEqual(list(path.parent.iterdir()), [path])
        path.write_text("{interrupted")
        self.assertEqual(state.load_intent(self.paths), intent)
        state.save_safemode(self.paths, {"mountBusy": True})
        self.assertTrue(state.load_safemode(self.paths)["mountBusy"])
        self.assertFalse(state.load_safemode(self.paths)["active"])
        state.save_mount_info(self.paths, {"pid": 23})
        self.assertEqual(state.load_mount_info(self.paths), {"pid": 23})
        state.clear_mount_info(self.paths)
        self.assertEqual(state.load_mount_info(self.paths), {})


class OverlayTests(Fixture):
    def test_mountinfo_and_disconnection(self):
        info = self.root / "mountinfo"
        point = self.root / "with space"
        escaped_point = str(point).replace(" ", r"\040")
        info.write_text(f"40 20 0:1 / {escaped_point} rw shared:3"
                        " - fuse.fuse-overlayfs fuse-overlayfs rw,user_id=1000\n")
        record, = overlay.parse_mountinfo(info)
        self.assertEqual(record.mount_point, point)
        self.assertEqual(overlay.find_mount_at(point, info), record)
        self.assertTrue(overlay.is_owned_mount(record, {"mountPoint": str(point), "mountId": 40}))
        self.assertFalse(overlay.is_owned_mount(record, {"mountPoint": str(point), "mountId": 41}))
        with patch.object(Path, "stat", side_effect=OSError(errno.ENOTCONN, "disconnected")):
            self.assertTrue(overlay.is_disconnected_mount(point))

    def test_mount_validation(self):
        args = (self.lower, self.upper, self.paths.work, self.paths.merged)
        overlay.validate_mount_paths(*args)
        for work in (self.upper, self.upper / "nested", self.root / "a:b", self.root / "a,b"):
            with self.subTest(work=work), self.assertRaises(ValueError):
                overlay.validate_mount_paths(self.lower, self.upper, work, self.paths.merged)
        self.paths.merged.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            overlay.validate_mount_paths(*args)
        self.paths.merged.unlink()
        self.paths.merged.mkdir()
        (self.paths.merged / "keep").touch()
        with self.assertRaisesRegex(ValueError, "not empty"):
            overlay.validate_mount_paths(*args)
        with patch.object(overlay, "find_mount_at",
                          return_value=overlay.Mount(self.paths.merged, "tmpfs", "tmpfs", (), 10)):
            with self.assertRaisesRegex(ValueError, "Foreign mount"):
                overlay.validate_mount_paths(*args)

    def test_mount_command(self):
        self.assertEqual(overlay.build_mount_command(self.lower, self.upper, self.paths.work,
                                                    self.paths.merged, 1000, 1000),
                         ["fuse-overlayfs", "-f", "-o", f"lowerdir={self.lower},upperdir={self.upper},"
                          f"workdir={self.paths.work},squash_to_uid=1000,squash_to_gid=1000",
                          str(self.paths.merged)])
        with patch.object(overlay.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "fusermount3: Device or resource busy\n"
            run.return_value.stdout = ""
            self.assertEqual(overlay.unmount_merged(self.paths.merged),
                             (False, True, "fusermount3: Device or resource busy"))

    def test_managed_mount_uses_the_callers_resolved_paths(self):
        manager_environment = "\n".join((
            f"ATMOSPHERA_SYSTEM_SHELL_DIR='{self.lower}'",
            f"ATMOSPHERA_STATE_DIR='{self.paths.state_dir.parent}'",
            f"XDG_DATA_HOME='{self.paths.root.parents[1]}'",
            f"XDG_RUNTIME_DIR='{self.paths.runtime_dir.parents[1]}'",
        ))
        with patch.object(overlay, "systemctl") as control:
            def show_property(*args, **_kwargs):
                stdout = {
                    ("show-environment",): manager_environment,
                    ("show", "-p", "LoadState", "--value", "--", overlay.MOUNT_UNIT): "loaded\n",
                }.get(args, "")
                return Mock(returncode=0, stdout=stdout)

            control.side_effect = show_property
            self.assertTrue(overlay.systemd_matches_paths(self.paths, self.lower))
            with patch.object(overlay, "require_overlay_supported"), \
                 patch.object(overlay, "ready_mount", side_effect=[False, True]):
                overlay.ensure_mount_active(self.paths, self.lower, True)
            control.assert_called_with("start", overlay.MOUNT_UNIT)
            manager_environment = manager_environment.replace("XDG_DATA_HOME=", "OTHER=")
            self.assertFalse(overlay.systemd_matches_paths(self.paths, self.lower))
            with patch.object(overlay, "require_overlay_supported"), \
                 patch.object(overlay, "ready_mount", side_effect=[False, True]), \
                 patch.object(overlay, "start_transient_mount") as transient:
                overlay.ensure_mount_active(self.paths, self.lower, True)
            transient.assert_called_once_with(self.paths, self.lower)

    def test_missing_static_mount_unit_uses_transient_mount(self):
        with patch.object(overlay, "require_overlay_supported"), \
             patch.object(overlay, "ready_mount", side_effect=[False, True]), \
             patch.object(overlay, "systemd_matches_paths", return_value=True), \
             patch.object(overlay, "systemctl", return_value=Mock(returncode=0, stdout="not-found\n")) as control, \
             patch.object(overlay, "start_transient_mount") as transient:
            overlay.ensure_mount_active(self.paths, self.lower, True)
        transient.assert_called_once_with(self.paths, self.lower)
        control.assert_called_once_with("show", "-p", "LoadState", "--value", "--", overlay.MOUNT_UNIT)

    def test_readiness_timeout_stops_started_mount_worker(self):
        for route in ("direct", "static", "transient"):
            with self.subTest(route=route), \
                 patch.object(overlay, "require_overlay_supported"), \
                 patch.object(overlay, "ready_mount", return_value=False), \
                 patch.object(overlay, "systemd_matches_paths", return_value=route == "static"), \
                 patch.object(overlay, "systemctl", return_value=Mock(returncode=0, stdout="loaded\n")) as control, \
                 patch.object(overlay, "start_transient_mount", return_value="transient.service"), \
                 patch.object(overlay.subprocess, "Popen") as process, \
                 patch.object(overlay.subprocess, "run", return_value=Mock(stdout="mount log")), \
                 patch.object(overlay.time, "monotonic", side_effect=[0, 10]):
                process.return_value.poll.return_value = None
                with self.assertRaisesRegex(RuntimeError, "overlay did not become ready"):
                    overlay.ensure_mount_active(self.paths, self.lower, route != "direct")
                if route == "direct":
                    process.return_value.terminate.assert_called_once()
                    process.return_value.wait.assert_called_once()
                    control.assert_not_called()
                else:
                    unit = overlay.MOUNT_UNIT if route == "static" else "transient.service"
                    control.assert_any_call("stop", unit)

    def test_teardown_passes_remaining_time_to_unit_query(self):
        unit = overlay.MOUNT_UNIT
        state.save_mount_info(self.paths, {"unit": unit})
        with patch.object(overlay, "systemctl", return_value=Mock(stdout="inactive\n")) as control, \
             patch.object(overlay.time, "monotonic", return_value=0):
            self.assertEqual(overlay.stop_mount_best_effort(self.paths, True), (True, False, ""))
        control.assert_called_once_with("show", "-p", "ActiveState", "--value", "--", unit, timeout=5)

    def test_prune_preserves_mode_and_xattr_overrides(self):
        for name in ("mode-only", "xattr-only", "inherited-xattr", "identical"):
            (self.lower / name).write_text("same\n")
            (self.upper / name).write_text("same\n")
        (self.upper / "mode-only").chmod(0o600)
        (self.lower / "mode-only").chmod(0o644)
        os.setxattr(self.upper / "xattr-only", "user.example", b"local")
        os.setxattr(self.lower / "inherited-xattr", "user.example", b"upstream")
        os.setxattr(self.upper / "identical", "user.fuseoverlayfs.example", b"internal")
        self.assertEqual(overlay.prune_identical_copy_ups(self.upper, self.lower), ["identical"])
        self.assertEqual({path.name for path in self.upper.iterdir()},
                         {"mode-only", "xattr-only", "inherited-xattr"})

    def test_override_classification_baselines_and_diff(self):
        (self.upper / "shell.qml").write_text("after\n")
        (self.lower / "deleted.qml").write_text("gone\n")
        (self.upper / ".wh.deleted.qml").touch()
        (self.upper / "added.qml").write_text("new\n")
        (self.upper / "binary").write_bytes(b"\0")
        (self.upper / "link").symlink_to("absent")
        baselines = overlay.sync_file_baselines(self.upper, self.lower, {"expired": "hash"})
        self.assertEqual(set(baselines), {"shell.qml", "deleted.qml"})
        (self.lower / "deleted.qml").write_text("updated\n")
        overrides = overlay.classify_upper_entries(self.upper, self.lower, baselines)
        self.assertEqual([(item["path"], item["kind"], item["upstreamChanged"]) for item in overrides],
                         [("added.qml", "added", False), ("binary", "added", False),
                          ("deleted.qml", "deleted", True), ("link", "added", False),
                          ("shell.qml", "modified", False)])
        self.assertEqual(overlay.unified_diff_for_overrides(self.upper, self.lower, "shell.qml"),
                         "--- a/shell.qml\n+++ b/shell.qml\n@@ -1 +1 @@\n-before\n+after\n")
        all_diffs = overlay.unified_diff_for_overrides(self.upper, self.lower)
        self.assertIn("--- /dev/null\n+++ b/added.qml", all_diffs)
        self.assertIn("--- a/deleted.qml\n+++ /dev/null", all_diffs)
        self.assertIn("Binary files /dev/null and b/binary differ", all_diffs)

    def test_prune_does_not_remove_a_visible_file_under_opacity(self):
        (self.upper / "shell.qml").write_text("before\n")
        for root in (self.upper, self.lower):
            (root / "replaced").mkdir()
            (root / "replaced/inherited").write_text("same\n")
        (self.upper / "replaced/.wh..wh..opq").touch()
        self.assertEqual(overlay.prune_identical_copy_ups(self.upper, self.lower), ["shell.qml"])
        self.assertTrue((self.upper / "replaced/inherited").is_file())

    def test_opaque_directory_reset_and_refusal_preserve_unrelated_paths(self):
        (self.lower / "replaced").mkdir()
        for name in ("inherited", "unrelated"):
            (self.lower / "replaced" / name).write_text(name)
        directory = self.upper / "replaced"
        directory.mkdir()
        marker = directory / overlay.OPAQUE_MARKER
        marker.touch()
        os.setxattr(directory, overlay.OPAQUE_XATTR, b"y")
        (directory / "inherited").write_text("edited")
        (directory / "added").write_text("new")
        with self.assertRaisesRegex(ValueError, "atmosphera dev reset replaced"):
            overlay.reset_upper_path(self.upper, self.lower, "replaced/inherited")
        self.assertEqual((directory / "inherited").read_text(), "edited")
        self.assertTrue(marker.exists())
        overlay.reset_upper_path(self.upper, self.lower, "replaced/added")
        self.assertFalse((directory / "added").exists())
        self.assertTrue(overlay.is_opaque_dir(directory))
        overlay.reset_upper_path(self.upper, self.lower, "replaced")
        self.assertFalse(directory.exists())
        self.assertEqual((self.lower / "replaced/unrelated").read_text(), "unrelated")

    def test_reset_whiteout_all_and_unsafe_paths(self):
        (self.upper / ".wh.shell.qml").touch()
        overlay.reset_upper_path(self.upper, self.lower, "shell.qml")
        self.assertFalse((self.upper / ".wh.shell.qml").exists())
        (self.upper / "symlink").symlink_to(self.lower, target_is_directory=True)
        for relative in ("../shell.qml", "/shell.qml", "symlink/shell.qml", ".wh.shell.qml"):
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                overlay.reset_upper_path(self.upper, self.lower, relative)
        self.paths.work.mkdir()
        (self.paths.work / "cache").touch()
        overlay.reset_all_upper(self.upper, self.paths.work)
        self.assertEqual(sorted(child.name for child in self.paths.root.iterdir()), ["upper", "work"])
        self.assertEqual(list(self.upper.iterdir()) + list(self.paths.work.iterdir()), [])
        self.assertTrue((self.lower / "shell.qml").exists())

    def test_reset_recurses_through_nested_nonopaque_directories(self):
        for root in (self.upper, self.lower):
            (root / "outer/branch/deeper").mkdir(parents=True)
            (root / "outer/empty").mkdir()
        (self.upper / "outer" / overlay.OPAQUE_MARKER).touch()
        target = "outer/branch/deeper/file"
        (self.lower / target).write_text("original")
        (self.upper / target).write_text("edited")
        sibling = self.lower / "outer/empty/sibling"
        nested = self.lower / "outer/branch/deeper/unrelated"
        for hidden in (sibling, nested):
            with self.subTest(hidden=hidden):
                hidden.touch()
                with self.assertRaisesRegex(ValueError, "atmosphera dev reset outer"):
                    overlay.reset_upper_path(self.upper, self.lower, target)
                self.assertEqual((self.upper / target).read_text(), "edited")
                hidden.unlink()
        sibling.touch()
        (self.upper / "outer/empty" / overlay.OPAQUE_MARKER).touch()
        nested.touch()
        (self.upper / "outer/branch/deeper/.wh.unrelated").touch()
        overlay.reset_upper_path(self.upper, self.lower, target)
        self.assertFalse(overlay.is_opaque_dir(self.upper / "outer"))
        self.assertTrue(overlay.is_opaque_dir(self.upper / "outer/empty"))
        self.assertTrue((self.upper / "outer/branch/deeper/.wh.unrelated").exists())

    def test_fallback_whiteout_on_ancestor_refuses_descendant_reset(self):
        (self.lower / "parent").mkdir()
        (self.lower / "parent/file").touch()
        marker = self.upper / ".wh.parent"
        marker.touch()
        with self.assertRaisesRegex(ValueError, "atmosphera dev reset parent"):
            overlay.reset_upper_path(self.upper, self.lower, "parent/file")
        self.assertTrue(marker.exists())
        overlay.reset_upper_path(self.upper, self.lower, "parent")
        self.assertFalse(marker.exists())


class InstalledFilesTests(Fixture):
    """An overlay is ready only over the installed files as they are now."""

    def setUp(self):
        super().setUp()
        (self.lower / "VERSION").write_text("1.0\n")
        (self.upper / "edit.qml").write_text("the user's edit\n")
        state.save_intent(self.paths, {"enabled": True})
        environment = patch.dict(os.environ, {"ATMOSPHERA_SYSTEM_SHELL_DIR": str(self.lower)})
        supported = patch.object(overlay, "require_overlay_supported")
        for override in (environment, supported):
            override.start()
            self.addCleanup(override.stop)
        overlay.prepare_mount(self.paths)
        (self.paths.merged / "shell.qml").write_text("before\n")
        mount = overlay.Mount(self.paths.merged, overlay.OVERLAY_TYPE, "fuse-overlayfs", (), 10)
        for module in (overlay, controller):
            override = patch.object(module, "find_mount_at", return_value=mount)
            override.start()
            self.addCleanup(override.stop)

    def install(self, version="1.0"):
        # A package manager writes each file anew and renames it into place.
        for name, text in (("VERSION", f"{version}\n"), ("shell.qml", "before\n")):
            (self.lower / "new").write_text(text)
            (self.lower / "new").replace(self.lower / name)

    def start(self, unmounted):
        with patch.object(overlay, "stop_mount_best_effort", return_value=unmounted) as stop, \
             patch.object(overlay, "start_transient_mount") as mount, \
             patch.object(overlay, "systemd_matches_paths", return_value=False), \
             patch.object(overlay.time, "monotonic", side_effect=[0, 10]), \
             patch.object(overlay, "stop_starting_mount"), \
             patch.object(overlay.subprocess, "run", return_value=Mock(stdout="")):
            try:
                overlay.ensure_mount_active(self.paths, self.lower, True)
            finally:
                self.calls = stop.call_count, mount.call_count

    def test_a_mount_fits_until_an_install_replaces_the_files(self):
        self.assertTrue(overlay.mount_fits_installed(state.load_mount_info(self.paths), self.lower))
        for version in ("1.1", "1.1", "1.0"):
            with self.subTest(version=version):
                info = {"installed": overlay.installed_identity(self.lower)}
                self.assertTrue(overlay.mount_fits_installed(info, self.lower))
                self.install(version)
                self.assertFalse(overlay.mount_fits_installed(info, self.lower))

    def test_a_record_from_before_the_identity_is_outdated(self):
        info = state.load_mount_info(self.paths)
        del info["installed"]
        self.assertFalse(overlay.mount_fits_installed(info, self.lower))

    def test_a_plain_start_keeps_the_mount(self):
        self.start((True, False, ""))
        self.assertEqual(self.calls, (0, 0))

    def test_a_start_after_an_install_mounts_anew(self):
        self.install()
        self.assertFalse(overlay.ready_mount(self.paths, self.lower))
        with self.assertRaisesRegex(RuntimeError, "did not become ready"):
            self.start((True, False, ""))  # Nothing is really mounted here.
        self.assertEqual(self.calls, (1, 1))
        self.assertEqual((self.upper / "edit.qml").read_text(), "the user's edit\n")

    def test_an_outdated_mount_in_use_is_left_alone_and_not_used(self):
        self.install()
        with self.assertRaisesRegex(RuntimeError, "updated.*Close .*turn on Developer Mode again"):
            self.start((False, True, "Device or resource busy"))
        self.assertEqual(self.calls, (1, 0))
        with self.assertRaisesRegex(RuntimeError, "could not be unmounted: timed out"):
            self.start((False, False, "timed out"))
        self.assertEqual((self.upper / "edit.qml").read_text(), "the user's edit\n")

    def test_status_tells_of_an_install_under_the_same_version(self):
        with patch.object(controller, "running_shell", return_value={}):
            self.assertFalse(controller.collect_status(self.paths, self.lower)["upstreamVersionChanged"])
            self.install()
            status = controller.collect_status(self.paths, self.lower)
        self.assertTrue(status["upstreamVersionChanged"])
        self.assertEqual((status["systemVersion"], status["mountVersion"]), ("1.0", "1.0"))

    def test_reload_is_refused_only_for_a_shell_in_an_outdated_overlay(self):
        merged, system = (str(folder / "shell.qml") for folder in (self.paths.merged, self.lower))
        with patch.object(controller, "running_shell") as shell, \
             patch.object(controller.subprocess, "run", return_value=Mock(returncode=0)) as run:
            shell.return_value = {"configPath": merged}
            self.assertEqual(controller.reload_shell(self.paths, self.lower), 0)
            self.install()
            shell.return_value = {"configPath": system}
            self.assertEqual(controller.reload_shell(self.paths, self.lower), 0)
            self.assertEqual(run.call_count, 2)
            shell.return_value = {"configPath": merged}
            with self.assertRaisesRegex(RuntimeError, "atmosphera dev on"):
                controller.reload_shell(self.paths, self.lower)
            self.assertEqual(run.call_count, 2)


class ControllerTests(Fixture):
    def setUp(self):
        super().setUp()
        self.lifecycle = Mock()
        for name in ("stop_shell", "launch_shell", "ensure_mount_active", "stop_mount_best_effort"):
            override = patch.object(controller, name, getattr(self.lifecycle, name))
            override.start()
            self.addCleanup(override.stop)
        service = patch.object(controller, "service_owns_launch", return_value=True)
        service.start()
        self.addCleanup(service.stop)

    def existing_mount(self):
        mount = overlay.Mount(self.paths.merged, "fuse.fuse-overlayfs", "fuse-overlayfs", (), 10)
        state.save_mount_info(self.paths, {"pid": os.getpid(), "mountId": 10,
                                           "mountPoint": str(self.paths.merged),
                                           "processStart": overlay.mount_process_start(os.getpid())})
        state.save_intent(self.paths, {"enabled": True})
        return patch.object(controller, "find_mount_at", return_value=mount)

    def test_off_records_unmount_result_before_shell_starts(self):
        for result in ((True, False, ""), (False, True, "busy")):
            with self.subTest(result=result):
                self.lifecycle.reset_mock()
                state.save_intent(self.paths, {"enabled": True})
                self.lifecycle.stop_mount_best_effort.return_value = result

                def observe_start(paths, _use_service):
                    self.assertFalse(state.load_intent(paths)["enabled"])
                    self.assertEqual(state.load_safemode(paths)["mountBusy"], result[1])

                self.lifecycle.launch_shell.side_effect = observe_start
                if result[0]:
                    controller.turn_off(self.paths, self.lower, True)
                else:
                    with self.assertRaisesRegex(RuntimeError, "could not be unmounted"):
                        controller.turn_off(self.paths, self.lower, True)
                self.assertEqual(self.lifecycle.mock_calls, [
                    call.stop_shell(self.paths, True), call.stop_mount_best_effort(self.paths, True),
                    call.launch_shell(self.paths, True),
                ])

    def test_on_remounts_before_starting_shell(self):
        self.lifecycle.stop_mount_best_effort.return_value = (True, False, "")
        with self.existing_mount(), patch.object(controller, "require_overlay_supported"):
            controller.turn_on(self.paths, self.lower, True)
        self.assertEqual(self.lifecycle.mock_calls, [
            call.stop_shell(self.paths, True), call.stop_mount_best_effort(self.paths, True),
            call.ensure_mount_active(self.paths, self.lower, True), call.launch_shell(self.paths, True),
        ])

    def test_on_busy_remount_restarts_shell_without_remounting(self):
        self.lifecycle.stop_mount_best_effort.return_value = (False, True, "busy")
        with self.existing_mount(), patch.object(controller, "require_overlay_supported"):
            with self.assertRaisesRegex(RuntimeError, "Close programs using"):
                controller.turn_on(self.paths, self.lower, True)
        self.assertTrue(state.load_intent(self.paths)["enabled"])
        self.assertEqual(self.lifecycle.mock_calls, [
            call.stop_shell(self.paths, True), call.stop_mount_best_effort(self.paths, True),
            call.launch_shell(self.paths, True),
        ])

    def test_on_fresh_mount_failure_keeps_running_shell(self):
        self.lifecycle.ensure_mount_active.side_effect = RuntimeError("mount failed")
        with patch.object(controller, "require_overlay_supported"), self.assertRaisesRegex(RuntimeError, "mount failed"):
            controller.turn_on(self.paths, self.lower, True)
        self.assertFalse(state.load_intent(self.paths)["enabled"])
        self.assertEqual(self.lifecycle.mock_calls, [call.ensure_mount_active(self.paths, self.lower, True)])


class DirectControllerTests(Fixture):
    def test_active_service_owns_only_the_matching_profile(self):
        with patch.object(controller, "systemctl", return_value=Mock(returncode=0)) as control, \
             patch.object(controller, "systemd_matches_paths", return_value=False) as matches:
            self.assertFalse(controller.service_owns_launch(False, self.paths, self.lower))
            control.assert_not_called()
            self.assertFalse(controller.service_owns_launch(True, self.paths, self.lower))
            matches.assert_called_once_with(self.paths, self.lower)
            matches.return_value = True
            self.assertTrue(controller.service_owns_launch(True, self.paths, self.lower))
            control.return_value.returncode = 3
            matches.reset_mock()
            self.assertFalse(controller.service_owns_launch(True, self.paths, self.lower))
            matches.assert_not_called()

    def test_systemd_detach_keeps_literal_filenames_off_execstart(self):
        for filename in ("${HOME}.qml", "%i.qml"):
            with self.subTest(filename=filename), patch.object(controller.subprocess, "run") as run:
                argv = ["reset", "--", filename]
                controller.detach_operation(self.paths, argv, True)
                command = list(map(os.fspath, run.call_args.args[0]))
                prefix = "--setenv=ATMOSPHERA_DEVMODE_ARGS="
                self.assertNotIn(filename, command)
                self.assertEqual(command[-1], "--from-env")
                payload, = (arg[len(prefix):] for arg in command if arg.startswith(prefix))
                self.assertEqual(json.loads(payload), argv)
                with patch.dict(os.environ, {"ATMOSPHERA_DEVMODE_ARGS": payload}), \
                     patch.object(controller, "apply_command", return_value=0) as apply:
                    self.assertEqual(controller.main(["--from-env"]), 0)
                    self.assertEqual(apply.call_args.args[2].file, filename)
                    self.assertNotIn("ATMOSPHERA_DEVMODE_ARGS", os.environ)

    def test_first_detached_action_creates_watchable_state_before_dispatch(self):
        records = []

        def observe_dispatch(*_args, **_kwargs):
            records.append(json.loads(self.paths.safemode_file.read_text()))

        with patch.object(controller.subprocess, "run", side_effect=observe_dispatch):
            controller.detach_operation(self.paths, ["on"], True)
            state.save_safemode(self.paths, {"active": True, "lastActionError": "keep"})
            controller.detach_operation(self.paths, ["off"], True)
        self.assertEqual(records, [state.SAFEMODE_DEFAULTS, {"active": True, "lastActionError": "keep"}])

    def test_detached_option_preserves_positional_flag_name(self):
        argv = ["--detached", "reset", "--", "--detached"]
        with patch.object(controller, "systemd_available", return_value=False), \
             patch.object(controller, "detach_operation") as detach:
            self.assertEqual(controller.apply_command(self.paths, self.lower, parse_args(argv), argv), 0)
        detach.assert_called_once_with(self.paths, ["reset", "--", "--detached"], False)

    def test_stop_signals_pinned_supervisor_before_owner_fallback(self):
        state.save_supervisor(self.paths, {"pid": 123, "processStart": "42"})
        events = Mock()
        process = events.pin.return_value
        process.fd = 23
        process.exited.return_value = True
        with patch.object(controller.shell_owner, "Process", events.pin), \
             patch.object(controller.signal, "pidfd_send_signal", events.signal), \
             patch.object(controller.subprocess, "run", events.run):
            controller.stop_shell(self.paths, False)
        self.assertEqual(events.mock_calls[:4], [
            call.pin(123, "42"), call.signal(23, signal.SIGTERM),
            call.pin().exited(60), call.pin().close(),
        ])
        self.assertEqual(events.mock_calls[4][0], "run")

    def test_mutation_error_is_persisted_then_dismissed(self):
        reset = ["reset", "../invalid"]
        with patch.object(controller, "systemd_available", return_value=False), \
             patch.object(controller, "reset_overrides",
                          side_effect=RuntimeError("Invalid override path")):
            with self.assertRaisesRegex(RuntimeError, "Invalid override path"):
                controller.apply_command(self.paths, self.lower, parse_args(reset), reset)
            self.assertEqual(state.load_safemode(self.paths)["lastActionError"],
                             "Invalid override path")
            state.save_safemode(self.paths, {**state.load_safemode(self.paths), "active": True})
            dismiss = ["dismiss-action-error"]
            controller.apply_command(self.paths, self.lower, parse_args(dismiss), dismiss)
        self.assertEqual(state.load_safemode(self.paths)["lastActionError"], "")
        self.assertTrue(state.load_safemode(self.paths)["active"])


class LauncherTests(Fixture):
    def test_startup_outcomes(self):
        outcome = launcher.Outcome
        for evidence, expected in (
            ({"duplicate": True, "unconfirmed_starts": 2}, outcome.DUPLICATE),
            ({}, outcome.WAIT),
            ({"elected": True}, outcome.WAIT),
            ({"election_expired": True}, outcome.ELECTION_TIMEOUT),
            ({"election_expired": True, "competing_owner": True}, outcome.COMPETING_OWNER),
            ({"elected": True, "initialization_expired": True}, outcome.INITIALIZATION_HUNG),
            ({"exit_code": 255}, outcome.FAILED_START),
            ({"exit_code": 0}, outcome.CLEAN_EXIT),
            ({"unconfirmed_starts": 2}, outcome.CRASH_LOOP),
            ({"intentional": True, "exit_code": -15}, outcome.INTENTIONAL_STOP),
            ({"intentional": True, "exit_code": -2}, outcome.INTENTIONAL_STOP),
            ({"bus_available": False, "unconfirmed_starts": 2}, outcome.INFRASTRUCTURE_ERROR),
            ({"elected": True, "stable": True}, outcome.READY),
        ):
            with self.subTest(evidence=evidence):
                self.assertEqual(launcher.classify_startup_outcome(**evidence), expected)

    def test_live_supervisor_leaves_unconfirmed_count_alone(self):
        state.save_intent(self.paths, {"enabled": True})
        state.save_safemode(self.paths, {"unconfirmedStarts": 1})
        identity = {"pid": os.getpid(), "processStart": controller.shell_owner.start_time(os.getpid())}
        state.save_supervisor(self.paths, identity)
        with patch.object(launcher, "ensure_mount_active") as mount, \
             patch.object(launcher.subprocess, "run") as prepare:
            self.assertEqual(launcher.start_devmode(self.paths, self.lower, [], False,
                                                   launcher.Supervisor()), 0)
        mount.assert_not_called()
        prepare.assert_not_called()
        self.assertEqual(state.load_safemode(self.paths)["unconfirmedStarts"], 1)
        self.assertEqual(state.load_supervisor(self.paths), identity)

    def test_election_deadline_starts_safe_mode_only_when_the_bus_name_is_free(self):
        for owner, expected in ((None, None), ((":1.20", 123), 1),
                                (controller.shell_owner.OwnerLookupError("bus unavailable"), 1)):
            with self.subTest(owner=owner):
                state.save_intent(self.paths, {"enabled": True})
                state.save_safemode(self.paths, state.SAFEMODE_DEFAULTS)
                supervisor = Mock(stop_signal=None)
                supervisor.spawn.return_value = supervisor.child
                supervisor.child.poll.return_value = None
                output = Mock()
                output.finish.return_value = ""
                lookup = (dict(side_effect=owner) if isinstance(owner, Exception)
                          else dict(return_value=owner))
                with patch.object(launcher, "Supervisor", return_value=supervisor), \
                     patch.object(launcher.signal, "signal"), \
                     patch.object(launcher, "resolve_system_shell_dir", return_value=self.lower), \
                     patch.object(launcher, "devmode_paths", return_value=self.paths), \
                     patch.object(launcher, "systemd_available", return_value=False), \
                     patch.object(launcher, "prepare_shell", return_value=None), \
                     patch.object(launcher, "ensure_mount_active"), \
                     patch.object(launcher, "ChildOutput", return_value=output), \
                     patch.object(launcher, "ELECTION_TIMEOUT", 0), \
                     patch.object(launcher.shell_owner, "owner", **lookup), \
                     patch.object(launcher.os, "execvpe") as exec_shell, \
                     patch.object(launcher, "stop_mount_best_effort", return_value=(True, False, "")):
                    result = launcher.launch_managed_shell([])
                self.assertEqual(result, expected or 0)
                supervisor.terminate.assert_called_once()
                self.assertFalse(self.paths.supervisor_file.exists())
                record = state.load_safemode(self.paths)
                self.assertEqual(record["unconfirmedStarts"], 0)
                self.assertEqual(record["active"], expected is None)
                self.assertEqual(state.load_intent(self.paths)["enabled"], expected is not None)
                if expected is None:
                    self.assertEqual(record["reason"], "election-timeout")
                    self.assertEqual(exec_shell.call_args.args[:2],
                                     ("qs", ["qs", "-n", "-p", str(self.lower / "shell.qml")]))
                else:
                    exec_shell.assert_not_called()

    def test_startup_error_summary_is_plain_and_prioritizes_qml(self):
        tail = b"Some output\n\x1b[31mERROR: Failed to load configuration\x1b[0m\n @shell.qml[2:49]: Syntax error\n"
        summary = launcher.error_summary(tail)
        self.assertEqual(summary, "ERROR: Failed to load configuration\n@shell.qml[2:49]: Syntax error")

    def test_command_line_reset_requires_file_or_all(self):
        self.assertEqual(parse_args(["reset", "shell.qml"]).file, "shell.qml")
        self.assertTrue(parse_args(["--detached", "reset", "--all"]).all)
        for argv in (["reset"], ["reset", "shell.qml", "--all"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                parse_args(argv)


if __name__ == "__main__":
    unittest.main(verbosity=2)
