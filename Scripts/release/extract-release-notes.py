#!/usr/bin/env python3
"""Write release notes from a tagged Atmosphera changelog."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def parse_release_version(tag_name):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag_name):
        raise ValueError(f"expected a release tag in vX.Y.Z form, got {tag_name!r}")
    return tag_name[1:]


def extract_changelog_section(changelog_text, version):
    lines = changelog_text.split("\n")
    heading = re.compile(rf"## \[{re.escape(version)}\](?: - .+)?")
    matches = [i for i, line in enumerate(lines) if heading.fullmatch(line.rstrip("\r"))]
    if len(matches) != 1:
        raise ValueError(f"CHANGELOG.md: expected one heading for {version}, found {len(matches)}")

    start = matches[0] + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    if start == end:
        raise ValueError(f"CHANGELOG.md: release notes for {version} are empty")
    return "\n".join(lines[start:end]) + "\n"


def git_output(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True,
    ).stdout.decode("utf-8")


def verify_release_notes(repo, tag_name, expected_commit, output_path):
    version = parse_release_version(tag_name)
    commit = git_output(repo, "rev-parse", "--verify", f"refs/tags/{tag_name}^{{commit}}").strip()
    if expected_commit is not None and commit != expected_commit:
        raise ValueError(f"{tag_name} resolves to {commit}, expected {expected_commit}")
    committed_version = git_output(repo, "show", f"{commit}:VERSION").strip()
    if committed_version != version:
        raise ValueError(f"tag {tag_name} disagrees with VERSION {committed_version!r}")

    changelog = git_output(repo, "show", f"{commit}:CHANGELOG.md")
    notes = extract_changelog_section(changelog, version)
    output_path = Path(output_path)
    with tempfile.NamedTemporaryFile(dir=output_path.parent, delete=False) as output:
        temporary_path = Path(output.name)
        try:
            output.write(notes.encode("utf-8"))
            output.close()
            temporary_path.replace(output_path)
        finally:
            temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag_name")
    parser.add_argument("output_path", type=Path)
    parser.add_argument("--expected-commit")
    args = parser.parse_args()
    try:
        verify_release_notes(Path.cwd(), args.tag_name, args.expected_commit, args.output_path)
    except subprocess.CalledProcessError as error:
        parser.exit(1, error.stderr.decode("utf-8", errors="replace"))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
