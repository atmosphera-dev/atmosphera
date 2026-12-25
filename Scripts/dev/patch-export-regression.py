#!/usr/bin/env python3
"""get-patches-from-commits.sh exports what was asked and never drops or publishes a commit. Guest only."""
import os
import unittest

from patch_tool_fixture import PatchToolTest

CREATED, UPDATED = 'created, oldest commit first', 'upstream branch updated'
EMPTY = '(empty commit, nothing to apply)'
# Fails one Git command and passes the others on.
GIT = '''#!/bin/bash
for word in "$@"; do
  if [ "$word" = "$FAIL_COMMAND" ]; then
    count=$(($(cat "$FAIL_COUNT") - 1)); echo "$count" > "$FAIL_COUNT"
    [ "$count" -gt 0 ] || exit 1
  fi
done
exec /usr/bin/git "$@"
'''


class PatchExportTest(PatchToolTest):
    def setUp(self):
        super().setUp()
        self.install('get-patches-from-commits.sh')
        self.base_commit = self.commit('start', a_txt='0\n', _gitignore='patches/*/\n')
        self.other = self.base / 'other'
        self.git('clone', '-q', self.repo, self.other)
        self.origin = self.base / 'origin.git'
        self.git('clone', '-q', '--bare', self.repo, self.origin)
        self.git('remote', 'add', 'origin', self.origin)
        self.git('remote', 'add', 'upstream', self.other)
        self.git('branch', 'upstream')
        self.git('push', '-q', 'origin', 'upstream')
        self.published = self.refs(self.origin)

    def tearDown(self):
        self.assertEqual(self.refs(self.origin), self.published, 'the tool changed the remote')

    def refs(self, cwd):
        return self.git('for-each-ref', '--format=%(refname) %(objectname)', cwd=cwd)

    def upstream_commits(self, *subjects):
        commits = [self.commit(subject, self.other, a_txt=subject + '\n') for subject in subjects]
        self.git('fetch', '-q', 'upstream')
        return commits

    def export(self, *args, **options):
        return self.run_tool('get-patches-from-commits.sh', *args, **options)

    def exports(self):
        patches = self.repo / 'patches'
        return sorted(path for path in patches.iterdir() if path.is_dir()) if patches.exists() else []

    def exported(self, directory):
        """Commits of the patch files, in the order of their names; the list must agree, empty commits aside."""
        files = sorted(directory.glob('*.patch'))
        commits = [path.read_text().split()[1] for path in files]
        listed = (directory / 'export.txt').read_text().splitlines()
        self.assertEqual([line for line in listed if not line.endswith(EMPTY)],
                         [f'{commit}  {path.name}' for commit, path in zip(commits, files)])
        return commits

    def branch(self):
        return self.git('rev-parse', 'refs/heads/upstream')

    def assert_failed(self, result, exports=0):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn(CREATED, result.stdout)
        self.assertNotIn(UPDATED, result.stdout)
        self.assertEqual(self.branch(), self.base_commit)
        self.assertEqual(len(self.exports()), exports)

    def test_new_commits_are_exported_and_fast_forwarded(self):
        commits = self.upstream_commits('one', 'two', 'three')
        result = self.export(answers='y\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.exported(self.exports()[0]), commits)
        self.assertEqual(self.branch(), commits[-1])
        self.assertIn(UPDATED, result.stdout)
        self.assertIn(f'git push origin {commits[-1]}:refs/heads/upstream', result.stdout)
        self.assertEqual(self.git('status', '--porcelain'), '')
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('already in sync', result.stdout)
        self.assertEqual(len(self.exports()), 1)

    def test_declined_or_unanswered_leaves_the_branch(self):
        self.upstream_commits('one')
        for number, answers in enumerate(('n\n', '', '\n'), 1):
            result = self.export(answers=answers)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(UPDATED, result.stdout)
            self.assertEqual(self.branch(), self.base_commit)
            self.assertEqual(len(self.exports()), number)

    def test_local_commits_on_the_branch_are_never_dropped(self):
        tree = self.base / 'local'
        self.git('worktree', 'add', '-q', tree, 'upstream')
        local = self.commit('local', tree, b_txt='local\n')
        self.git('worktree', 'remove', '--force', tree)
        for subjects in ((), ('one',)):
            commits = self.upstream_commits(*subjects)
            result = self.export(answers='y\n')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(UPDATED, result.stdout)
            self.assertNotIn('in sync', result.stdout)
            self.assertIn("can't be fast-forwarded", result.stdout)
            self.assertEqual(self.branch(), local)
            self.assertEqual([self.exported(path) for path in self.exports()], [commits] if commits else [])

    def test_missing_refs_are_not_in_sync(self):
        self.assert_failed(self.export())  # upstream/main was never fetched.
        self.upstream_commits('one')
        self.git('branch', '-q', '-D', 'upstream')
        result = self.export()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('in sync', result.stdout)
        self.assertEqual(self.exports(), [])
        self.git('branch', 'upstream', self.base_commit)

    def test_named_commits_and_ranges(self):
        one, two, three = self.upstream_commits('one', 'two', 'three')
        for args, expected in (((three, one), [three, one]), ((f'{one}..{three}',), [two, three]),
                               ((one, f'{one}..{three}', one[:10]), [one, two, three, one]),
                               (('upstream/main',), [three])):
            with self.subTest(args=args):
                earlier = set(self.exports())
                result = self.export(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                new, = set(self.exports()) - earlier
                self.assertEqual(self.exported(new), expected)
                self.assertEqual(self.branch(), self.base_commit)

    def test_an_invalid_argument_exports_nothing(self):
        one, two = self.upstream_commits('one', 'two')
        for invalid in ('missing', f'{one}..missing', '--output=x', f'{two}..{one}', ''):
            for args in ((one, invalid), (invalid, one)):
                with self.subTest(args=args):
                    self.assert_failed(self.export(*args))

    def test_merge_root_and_empty_commits(self):
        self.git('checkout', '-q', '-b', 'side', cwd=self.other)
        side = self.commit('side', self.other, b_txt='side\n')
        self.git('checkout', '-q', 'main', cwd=self.other)
        empty = self.commit('empty', self.other, True)
        self.git('merge', '-q', '--no-edit', 'side', cwd=self.other)
        merge = self.head(self.other)
        self.git('fetch', '-q', 'upstream')
        self.assert_failed(self.export(merge))
        result = self.export(self.base_commit, answers='')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.exported(self.exports()[0]), [self.base_commit])
        earlier = set(self.exports())
        result = self.export(answers='y\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        new, = set(self.exports()) - earlier
        # The empty commit is named as such and has no file that apply-patch.sh would fail on.
        self.assertEqual(self.exported(new), [side])
        self.assertIn(f'{empty}  {EMPTY}', (new / 'export.txt').read_text().splitlines())
        self.assertIn(f'{empty}  {EMPTY}', result.stdout)
        self.assertIn(f'1 patch(es) {CREATED}', result.stdout)
        self.assertEqual(self.branch(), merge)
        result = self.export(empty)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f'0 patch(es) {CREATED}', result.stdout)

    def test_a_failed_export_moves_nothing(self):
        self.upstream_commits('one', 'two')
        tools = self.base / 'bin'
        tools.mkdir()
        (tools / 'git').write_text(GIT)
        (tools / 'git').chmod(0o755)
        count = self.base / 'count'
        self.env.update(FAIL_COMMAND='format-patch', FAIL_COUNT=str(count))
        for number, failing in enumerate((1, 2), 1):
            count.write_text(str(failing))
            result = self.export(answers='y\n', path=tools)
            self.assert_failed(result, exports=number)
            self.assertIn('incomplete', result.stderr)
        self.assertEqual([path for path in self.exports() if (path / 'export.txt').exists()], [])

    def test_a_branch_that_moved_meanwhile_is_left_alone(self):
        """Something else moves a ref after the export, before the update."""
        one, two = self.upstream_commits('one', 'two')
        tools = self.base / 'bin'
        tools.mkdir()
        for ref in ('refs/heads/upstream', 'refs/remotes/upstream/main'):
            with self.subTest(ref=ref):
                self.git('update-ref', 'refs/heads/upstream', self.base_commit)
                self.git('update-ref', 'refs/remotes/upstream/main', two)
                # The export ends with one find; the refs were read before it.
                (tools / 'find').write_text(f'#!/bin/bash\n/usr/bin/git update-ref {ref} {one}\nexec /usr/bin/find "$@"\n')
                (tools / 'find').chmod(0o755)
                result = self.export(answers='y\n', path=tools)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(CREATED, result.stdout)
                self.assertNotIn(UPDATED, result.stdout)
                self.assertEqual(self.branch(), one if ref == 'refs/heads/upstream' else self.base_commit)

    def test_a_branch_checked_out_at_the_last_moment_is_left_alone(self):
        """The checkout comes after every earlier look at the worktrees, right before Git updates the ref."""
        self.upstream_commits('one')
        tree = self.base / 'linked'
        self.git('worktree', 'add', '-q', '--detach', tree)
        tools = self.base / 'bin'
        tools.mkdir()
        (tools / 'git').write_text('#!/bin/bash\nif [ "$1" = update-ref ]; then\n'
                                   f'  /usr/bin/git -C "{tree}" switch -q upstream\nfi\nexec /usr/bin/git "$@"\n')
        (tools / 'git').chmod(0o755)
        result = self.export(answers='y\n', path=tools)
        self.assertEqual(self.git('symbolic-ref', 'HEAD', cwd=tree), 'refs/heads/upstream')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(UPDATED, result.stdout)
        self.assertEqual(self.branch(), self.base_commit)
        self.assertEqual(self.git('status', '--porcelain', cwd=tree), '')
        self.git('update-ref', 'refs/heads/upstream', self.base_commit)  # No lock is left.

    def test_a_checked_out_branch_is_left_alone(self):
        commit, = self.upstream_commits('one')
        tree = self.base / 'linked'
        self.git('worktree', 'add', '-q', tree, 'upstream')
        result = self.export(answers='y\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(UPDATED, result.stdout)
        self.assertIn(f'git merge --ff-only {commit}', result.stderr)
        self.assertEqual(self.head(tree), self.base_commit)
        self.assertEqual(self.git('status', '--porcelain', cwd=tree), '')

    def test_earlier_files_stay(self):
        one, = self.upstream_commits('one')
        earlier = self.repo / 'patches/0001-one.patch'
        earlier.parent.mkdir()
        earlier.write_text('edited by hand\n')
        result = self.export(one, cwd=earlier.parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(earlier.read_text(), 'edited by hand\n')
        self.assertEqual(self.exported(self.exports()[0]), [one])

    def test_user_configuration_does_not_change_the_files(self):
        one, = self.upstream_commits('one')
        for name, value in (('format.coverLetter', 'true'), ('format.suffix', '.txt'), ('log.showRoot', 'false'),
                            ('format.outputDirectory', os.fspath(self.base / 'elsewhere'))):
            self.git('config', name, value)
        for commit in (one, self.base_commit):
            result = self.export(commit)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(commit for path in self.exports() for commit in self.exported(path)),
                         sorted([one, self.base_commit]))


if __name__ == '__main__':
    unittest.main()
