import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("extract-release-notes.py")
SPEC = importlib.util.spec_from_file_location("extract_release_notes", SCRIPT)
extractor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(extractor)

TAG = "v0.15.3"
VERSION = "0.15.3"
# Normalized github-release-tagged-changelog.md from the v0.15.3 incident.
EXPECTED_NOTES = """### 2026-12-12

**Breaking**

The Playground now colors its own code, so the Nix package no longer
adds KDE's syntax highlighter; remove `playgroundSyntaxSupport` from
Nix overrides. Wallhaven is no longer handled specially by the shell:
it no longer offers to install the plugin or copies legacy Wallhaven
preferences into plugin settings on installation.

- Drop the optional Playground syntax package from Nix (`ca520a311`)
- Remove the shell's Wallhaven install offer and settings import (`0f8db495d`)

**Docs**

The development guide now tells Nix users how to update existing
overrides. Delete the old option rather than setting it to false.

- Document the Playground Nix override removal (`40f7adea8`)
"""


class ReleaseNotesTest(unittest.TestCase):
    def test_parse_release_version(self):
        self.assertEqual(extractor.parse_release_version(TAG), VERSION)
        for ref in ("refs/heads/v0.15.3", "main", "v0.15", "v0.15.3-rc.1"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                extractor.parse_release_version(ref)

    def test_extract_changelog_section(self):
        changelog = (
            "## [0.15.30] - newer\nWrong section\n"
            "## [0.15.3-rc.1]\nWrong section\n"
            "## [0.15.3]\n \t\n### Details\nNotes with Markdown spacing  \n\n"
            "## [0.15.2]\nWrong section\n"
        )
        self.assertEqual(
            extractor.extract_changelog_section(changelog, VERSION),
            "### Details\nNotes with Markdown spacing  \n",
        )


class ReleaseNotesGitTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.output = self.repo / "release_notes.md"
        self.git("init", "--quiet")
        self.git("config", "user.name", "Release fixture")
        self.git("config", "user.email", "release@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def tag_release(self, changelog, version=VERSION):
        (self.repo / "VERSION").write_text(f"{version}\n", encoding="utf-8")
        (self.repo / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
        self.git("add", "VERSION", "CHANGELOG.md")
        self.git("commit", "-m", "Merge release", "-m", f"Release {VERSION}")
        self.git("tag", "-fa", TAG, "-m", "Annotated tag body")
        return self.git("rev-parse", "HEAD")

    def extract(self, tag, commit):
        return subprocess.run(
            [sys.executable, SCRIPT, tag, self.output, "--expected-commit", commit],
            cwd=self.repo, capture_output=True, text=True,
        )

    def test_intact_and_peeled_tags_match_normalized_release_notes(self):
        changelog = (
            f"## [0.15.4]\nWrong section\n## [{VERSION}] - 2026-12-12\n\n"
            f"{EXPECTED_NOTES}\n## [0.15.2]\nWrong section\n"
        )
        commit = self.tag_release(changelog)
        self.assertEqual(self.git("cat-file", "-t", f"refs/tags/{TAG}"), "tag")
        extractor.verify_release_notes(self.repo, TAG, commit, self.output)
        self.assertEqual(self.output.read_bytes(), EXPECTED_NOTES.encode("utf-8"))

        self.output.unlink()
        self.git("fetch", "--no-tags", ".", f"+{commit}:refs/tags/{TAG}")
        self.assertEqual(self.git("cat-file", "-t", f"refs/tags/{TAG}"), "commit")
        self.assertEqual(self.git("tag", "-l", "--format=%(contents:body)", TAG), f"Release {VERSION}")
        result = self.extract(TAG, commit)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_bytes(), EXPECTED_NOTES.encode("utf-8"))

    def test_invalid_inputs_fail_without_output(self):
        heading = f"## [{VERSION}]"
        valid_changelog = f"{heading}\nNotes\n"
        cases = (
            ("missing section", "No section\n", VERSION, TAG),
            ("whitespace-only section", f"{heading}\n \t\n", VERSION, TAG),
            ("duplicate heading", f"{valid_changelog}{heading} - same version\nOther\n", VERSION, TAG),
            ("prefix collision", "## [0.15.30]\nDifferent version\n", VERSION, TAG),
            ("VERSION mismatch", valid_changelog, "0.15.2", TAG),
            ("non-tag ref", valid_changelog, VERSION, "refs/heads/v0.15.3"),
        )
        for label, changelog, version, tag in cases:
            with self.subTest(case=label):
                result = self.extract(tag, self.tag_release(changelog, version))
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.output.exists())

        commit = self.git("rev-parse", "HEAD^")
        result = self.extract(TAG, commit)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())
