#!/usr/bin/env python3
"""Unit checks for native fixture workspace selection; run inside the assigned VM."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from guest_profile import GuestProfile, HeadlessWaylandProfile, ProfileBlocked
from native_settings_controls import fixture_workspace


class FixtureWorkspaceTest(unittest.TestCase):
    def test_active_profile_owns_fixture_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            nested = workspace / 'task' / 'tmp'
            nested.mkdir(parents=True, mode=0o700)
            profile = GuestProfile.__new__(GuestProfile)
            profile.workspace = workspace
            profile.uid = os.getuid()
            profile.verify = Mock()
            with patch('native_settings_controls.current_profile', return_value=profile):
                with patch.dict(os.environ, TMPDIR=str(nested)):
                    self.assertEqual(fixture_workspace(profile), workspace)
                    profile.verify.assert_called_once_with(require_console=True)
                    nested.chmod(0o755)
                    with self.assertRaisesRegex(ProfileBlocked, 'private canonical'):
                        fixture_workspace(profile)
                    nested.chmod(0o700)
                link = workspace / 'tmp-link'
                link.symlink_to(nested)
                with patch.dict(os.environ, TMPDIR=str(link)):
                    with self.assertRaisesRegex(ProfileBlocked, 'private canonical'):
                        fixture_workspace(profile)
                with self.assertRaisesRegex(ProfileBlocked, 'active VM profile'):
                    fixture_workspace(GuestProfile.__new__(GuestProfile))

    def test_headless_profile_cannot_admit_live_native_controls(self):
        profile = HeadlessWaylandProfile.__new__(HeadlessWaylandProfile)
        with patch('native_settings_controls.current_profile', return_value=profile):
            with self.assertRaisesRegex(ProfileBlocked, 'active VM profile'):
                fixture_workspace(profile)

    def test_legacy_scope_unchanged(self):
        with patch.dict(os.environ, TMPDIR='/home/tester/Projects/atcq/tmp'):
            with patch('native_settings_controls.subprocess.check_output', return_value='wrong-uuid'):
                with self.assertRaises(AssertionError):
                    fixture_workspace(None)
            with patch('native_settings_controls.subprocess.check_output',
                       return_value='12f17a02-25e9-474c-9dae-fea092c2d2be\n'):
                self.assertEqual(fixture_workspace(None), Path('/home/tester/Projects/atcq'))


if __name__ == '__main__':
    unittest.main()
