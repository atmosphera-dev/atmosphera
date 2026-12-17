#!/usr/bin/env python3
"""Unit checks for DevMode paths, override bookkeeping and startup decisions."""

import errno
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))

from src.devmode import controller, launcher, overlay, paths, state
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
        self.assertEqual(paths.devmode_paths({"XDG_STATE_HOME": str(self.root)}).runtime_dir,
                         self.root / "atmosphera/devmode/runtime")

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
                    controller.turn_off(self.paths, True)
                else:
                    with self.assertRaisesRegex(RuntimeError, "could not be unmounted"):
                        controller.turn_off(self.paths, True)
                self.assertEqual(self.lifecycle.mock_calls, [
                    call.stop_shell(True), call.stop_mount_best_effort(self.paths, True),
                    call.launch_shell(self.paths, True),
                ])

    def test_on_remounts_before_starting_shell(self):
        self.lifecycle.stop_mount_best_effort.return_value = (True, False, "")
        with self.existing_mount(), patch.object(controller, "require_overlay_supported"):
            controller.turn_on(self.paths, self.lower, True)
        self.assertEqual(self.lifecycle.mock_calls, [
            call.stop_shell(True), call.stop_mount_best_effort(self.paths, True),
            call.ensure_mount_active(self.paths, self.lower, True), call.launch_shell(self.paths, True),
        ])

    def test_on_busy_remount_restarts_shell_without_remounting(self):
        self.lifecycle.stop_mount_best_effort.return_value = (False, True, "busy")
        with self.existing_mount(), patch.object(controller, "require_overlay_supported"):
            with self.assertRaisesRegex(RuntimeError, "Close programs using"):
                controller.turn_on(self.paths, self.lower, True)
        self.assertTrue(state.load_intent(self.paths)["enabled"])
        self.assertEqual(self.lifecycle.mock_calls, [
            call.stop_shell(True), call.stop_mount_best_effort(self.paths, True),
            call.launch_shell(self.paths, True),
        ])

    def test_on_fresh_mount_failure_keeps_running_shell(self):
        self.lifecycle.ensure_mount_active.side_effect = RuntimeError("mount failed")
        with patch.object(controller, "require_overlay_supported"), self.assertRaisesRegex(RuntimeError, "mount failed"):
            controller.turn_on(self.paths, self.lower, True)
        self.assertFalse(state.load_intent(self.paths)["enabled"])
        self.assertEqual(self.lifecycle.mock_calls, [call.ensure_mount_active(self.paths, self.lower, True)])


class LauncherTests(unittest.TestCase):
    def test_startup_outcomes(self):
        outcome = launcher.Outcome
        for evidence, expected in (
            ({"duplicate": True, "unconfirmed_starts": 2}, outcome.DUPLICATE),
            ({}, outcome.WAIT),
            ({"elected": True}, outcome.WAIT),
            ({"election_expired": True}, outcome.ELECTION_TIMEOUT),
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
