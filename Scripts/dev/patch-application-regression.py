#!/usr/bin/env python3
"""apply-patch.sh keeps the contributor's work and only reports what happened. Guest only."""
import unittest

from patch_tool_fixture import PatchToolTest

TEXT = ''.join(f'line {number}\n' for number in range(1, 21))
UPSTREAM = TEXT.replace('line 2\n', 'line 2 upstream\n')
SUCCESS = 'Patch applied successfully'


class PatchApplicationTest(PatchToolTest):
    def setUp(self):
        super().setUp()
        self.install('apply-patch.sh')
        self.start = self.commit('start', a_txt=TEXT, b_txt=TEXT, c_txt='c\n')
        # The patches come from a clone that stands in for the other project.
        self.other = self.base / 'other'
        self.git('clone', '-q', self.repo, self.other)
        self.patch = self.make_patch('fix.patch', dict(a_txt=UPSTREAM))

    def make_patch(self, name, *commits):
        self.git('reset', '-q', '--hard', self.start, cwd=self.other)
        for number, files in enumerate(commits):
            self.commit(f'upstream {number}', self.other, **files)
        path = self.base / name
        path.write_text(self.git('format-patch', '--stdout', f'{self.start}..HEAD', cwd=self.other) + '\n')
        return path

    def apply(self, *args, **options):
        return self.run_tool('apply-patch.sh', *args, **options)

    def read(self, name):
        return (self.repo / name).read_text()

    def edit(self, name, text):
        (self.repo / name).write_text(text)

    def stashes(self):
        return self.git('stash', 'list', '--format=%H').splitlines()

    def assert_clean_state(self):
        """No unfinished git am and nothing left behind in the Git directory."""
        names = [path.name for path in (self.repo / '.git').iterdir()]
        self.assertNotIn('rebase-apply', names)
        self.assertEqual([name for name in names if name.startswith('apply-patch.')], [])

    def assert_not_applied(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn(SUCCESS, result.stdout)
        self.assertTrue(self.patch.exists())

    def test_a_clean_patch_is_committed(self):
        result = self.apply('-y', '-d', self.patch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(SUCCESS, result.stdout)
        self.assertEqual(self.git('log', '-1', '--format=%s %P'), f'upstream 0 {self.start}')
        self.assertEqual(self.read('a.txt'), UPSTREAM)
        self.assertFalse(self.patch.exists())
        self.assertEqual(self.stashes(), [])
        self.assert_clean_state()

    def test_answers_decide(self):
        result = self.apply(self.patch, answers='n\n')
        self.assertEqual((result.returncode, self.head()), (0, self.start))
        self.edit('b.txt', 'mine\n')
        result = self.apply(self.patch, answers='y\nn\n')
        self.assert_not_applied(result)
        self.assertEqual((self.head(), self.read('b.txt'), self.stashes()), (self.start, 'mine\n', []))
        result = self.apply(self.patch, answers='y\ny\nn\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.head(), self.start)
        self.assertTrue(self.patch.exists())
        self.assert_clean_state()

    def test_no_answer_keeps_the_patch(self):
        result = self.apply('-y', self.patch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.patch.exists())

    def test_staged_and_unstaged_changes_come_back(self):
        earlier = self.earlier_stash()
        staged, both = TEXT.replace('line 20\n', 'staged\n'), TEXT.replace('line 20\n', 'staged and edited\n')
        self.edit('b.txt', staged)
        self.git('add', 'b.txt')
        self.edit('b.txt', both)
        self.edit('c.txt', 'unstaged\n')
        self.edit('new.txt', 'untracked\n')
        result = self.apply('-y', '-d', self.patch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git('show', 'HEAD:a.txt') + '\n', UPSTREAM)
        self.assertEqual(self.git('show', ':b.txt') + '\n', staged)
        self.assertEqual(self.git('show', ':c.txt'), 'c')
        self.assertEqual([self.read(name) for name in ('b.txt', 'c.txt', 'new.txt')], [both, 'unstaged\n', 'untracked\n'])
        self.assertEqual(self.stashes()[1:], [earlier])
        self.assertIn(self.stashes()[0], result.stdout)

    def earlier_stash(self):
        self.edit('c.txt', 'an older stash\n')
        self.git('stash', 'push', '-q', '-m', 'older')
        return self.stashes()[0]

    def test_changes_that_conflict_stay_in_the_stash(self):
        mine = TEXT.replace('line 2\n', 'line 2 mine\n')
        self.edit('a.txt', mine)
        result = self.apply('-y', '-d', self.patch)
        self.assert_not_applied(result)
        self.assertNotIn('Restored', result.stdout)
        self.assertEqual(len(self.stashes()), 1)
        self.assertIn(self.stashes()[0], result.stderr)
        self.assertEqual(self.git('show', self.stashes()[0] + ':a.txt') + '\n', mine)
        self.assertEqual(self.git('show', 'HEAD:a.txt') + '\n', UPSTREAM)

    def test_a_failed_stash_applies_nothing(self):
        self.edit('b.txt', 'mine\n')
        (self.repo / '.git/refs/stash').mkdir()
        (self.repo / '.git/refs/stash/in-the-way').write_text('x')
        result = self.apply('-y', '-r', '-d', self.patch)
        self.assert_not_applied(result)
        self.assertEqual((self.head(), self.read('b.txt'), self.read('a.txt')), (self.start, 'mine\n', TEXT))

    def test_a_failed_mailbox_is_undone_as_a_whole(self):
        self.commit('ours', b_txt=TEXT.replace('line 2\n', 'line 2 ours\n'))
        ours = self.head()
        self.patch = self.make_patch('two.patch', dict(a_txt=UPSTREAM), dict(b_txt=UPSTREAM))
        self.edit('c.txt', 'mine\n')
        result = self.apply('-y', '-d', self.patch, answers='n\n')
        self.assert_not_applied(result)
        self.assertEqual((self.head(), self.read('a.txt'), self.read('c.txt')), (ours, TEXT, 'mine\n'))
        self.assertIn('Restored', result.stdout)
        self.assert_clean_state()

    def test_rejected_hunks_are_not_success(self):
        self.commit('ours', b_txt=TEXT.replace('line 2\n', 'line 2 ours\n'))
        ours = self.head()
        self.patch = self.make_patch('partial.patch', dict(a_txt=UPSTREAM, b_txt=UPSTREAM))
        self.edit('old name.rej', 'left by an earlier patch\n')
        self.edit('c.txt', 'mine\n')
        result = self.apply('-y', '-r', '-d', self.patch)
        self.assert_not_applied(result)
        self.assertEqual((self.head(), self.read('a.txt'), self.read('c.txt')), (ours, UPSTREAM, 'mine\n'))
        self.assertIn('line 2 upstream', self.read('b.txt.rej'))
        self.assertIn('b.txt.rej', result.stdout)
        self.assertNotIn('old name.rej', result.stdout)
        # Written again by a second run, the same file belongs to that run.
        self.git('checkout', '-q', '--', 'a.txt')
        self.assertIn('b.txt.rej', self.apply('-y', '-r', self.patch).stdout)

    def test_a_patch_for_a_missing_file_is_not_success(self):
        self.git('rm', '-q', 'b.txt')
        self.commit('without b')
        self.patch = self.make_patch('missing.patch', dict(a_txt=UPSTREAM, b_txt=UPSTREAM))
        result = self.apply('-y', '-r', '-d', self.patch)
        self.assert_not_applied(result)
        self.assertIn('b.txt', result.stdout + result.stderr)
        self.assertFalse((self.repo / 'b.txt').exists())

    def test_a_refused_commit_is_not_success(self):
        """The patch fits, but a hook, like a failing signature, stops the commit."""
        hook = self.repo / '.git/hooks/applypatch-msg'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\necho refused by the hook >&2\nexit 1\n')
        hook.chmod(0o755)
        result = self.apply('-y', '-r', '-d', self.patch)
        self.assert_not_applied(result)
        self.assertIn('refused by the hook', result.stdout + result.stderr)
        self.assertIn('not committed', result.stdout)
        self.assertEqual((self.head(), self.read('a.txt')), (self.start, UPSTREAM))

    def test_an_input_that_is_no_patch_changes_nothing(self):
        self.patch.write_text('not a patch\n')
        self.edit('c.txt', 'mine\n')
        self.assert_not_applied(self.apply('-y', '-r', '-d', self.patch))
        self.assertEqual((self.head(), self.read('a.txt'), self.read('c.txt')), (self.start, TEXT, 'mine\n'))
        for args in ((self.base / 'missing.patch',), (self.patch, self.patch), ()):
            self.assertNotEqual(self.apply('-y', *args).returncode, 0)
        self.assert_clean_state()

    def test_an_operation_of_the_contributor_is_left_alone(self):
        self.commit('ours', a_txt=TEXT.replace('line 2\n', 'line 2 ours\n'))
        self.assertNotEqual(self.git('am', self.patch, check=False).returncode, 0)
        state = self.repo / '.git/rebase-apply'
        before = {path.name: path.read_bytes() for path in state.iterdir() if path.is_file()}
        self.edit('c.txt', 'mine\n')
        second = self.make_patch('second.patch', dict(b_txt=UPSTREAM))
        result = self.apply('-y', '-r', '-d', second)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rebase-apply', result.stderr)
        self.assertEqual({path.name: path.read_bytes() for path in state.iterdir() if path.is_file()}, before)
        self.assertEqual((self.read('b.txt'), self.read('c.txt'), self.stashes()), (TEXT, 'mine\n', []))
        self.assertTrue(second.exists())

    def test_a_tracked_patch_with_edits_is_applied_as_shown(self):
        tracked = self.repo / 'tracked.patch'
        self.commit('track a patch', tracked_patch='not a patch yet\n')
        tracked.write_text(self.patch.read_text())
        result = self.apply('-y', tracked)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.read('a.txt'), UPSTREAM)
        self.assertEqual(tracked.read_text(), self.patch.read_text())

    def test_a_patch_that_was_replaced_is_not_deleted(self):
        hook = self.repo / '.git/hooks/post-applypatch'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f'#!/bin/sh\necho another patch > "{self.patch}"\n')
        hook.chmod(0o755)
        result = self.apply('-y', '-d', self.patch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.patch.read_text(), 'another patch\n')

    def test_linked_worktree_and_subdirectory(self):
        tree = self.base / 'linked'
        self.git('worktree', 'add', '-q', '-b', 'linked', tree)
        (tree / 'c.txt').write_text('mine\n')
        (tree / 'deep').mkdir()
        # A stale state in the main worktree is not this worktree's.
        (self.repo / '.git/rebase-apply').mkdir()
        result = self.apply('-y', '-r', self.patch, cwd=tree / 'deep')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(((tree / 'a.txt').read_text(), (tree / 'c.txt').read_text()), (UPSTREAM, 'mine\n'))
        self.assertTrue((self.repo / '.git/rebase-apply').is_dir())
        self.assertEqual(self.head(), self.start)

    def test_an_interrupted_run_brings_the_changes_back(self):
        """The terminal goes away while the patch is being applied."""
        hook = self.repo / '.git/hooks/post-applypatch'
        hook.parent.mkdir(exist_ok=True)
        # The hook's parent is git am, and that one's parent is the tool.
        hook.write_text('#!/bin/sh\nkill -TERM "$(ps -o ppid= -p "$PPID" | tr -d " ")"\n')
        hook.chmod(0o755)
        self.edit('c.txt', 'mine\n')
        result = self.apply('-y', '-d', self.patch)
        self.assertEqual(result.returncode, 143, result.stdout + result.stderr)
        self.assertNotIn(SUCCESS, result.stdout)
        self.assertEqual(self.read('c.txt'), 'mine\n')
        self.assertTrue(self.patch.exists())


if __name__ == '__main__':
    unittest.main()
