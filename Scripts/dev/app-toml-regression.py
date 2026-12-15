#!/usr/bin/env python3
"""TOML preservation regressions, authored for later authorized execution.

No real user configurations are read. Filesystem/CLI cases use private fixtures
and must run with TMPDIR in the authorized guest's disk-backed workspace.
"""

from pathlib import Path
from codecs import BOM_UTF8
from contextlib import redirect_stderr, redirect_stdout
import errno
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

from workspace_guard import require_disk_backed_paths


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'Scripts/python/src/theming'))
import config_toml as owner

CLI = ROOT / 'Scripts/python/src/theming/apply-toml-theme.py'
HOOK = ROOT / 'Scripts/bash/template-apply.sh'
CLI_SPEC = importlib.util.spec_from_file_location('apply_toml_theme', CLI)
cli = importlib.util.module_from_spec(CLI_SPEC)
CLI_SPEC.loader.exec_module(cli)


class SourceSpans(unittest.TestCase):
    def test_string_tokens_and_delimiters_do_not_expose_quoted_syntax(self):
        for token in ('"a\\\"[x]"', "'a[x]'", '"""a\n[x]\n"""',
                      "'''a\n[x]\n'''", '"""ends with quote""""',
                      "'''ends with two quotes'''''", '"""escaped \\\n  text"""'):
            with self.subTest(token=token):
                self.assertEqual(owner.string_end(token, 0), len(token))
                self.assertEqual(owner.delimiter(token + '=0', 0, '=', len(token) + 2), len(token))
        value = '["a]", # ] ignored\n { x = "}" }]'
        self.assertEqual(owner.delimiter(value + '\n', 0, '\n', len(value) + 1), len(value))
        with self.assertRaises(ValueError):
            owner.string_end('"unfinished', 0)
        for invalid in ('[{]', '['):
            with self.assertRaises(ValueError):
                owner.delimiter(invalid, 0, '\n', len(invalid))

    def test_trivia_key_decoding_and_encoding(self):
        self.assertEqual(owner.skip_trivia(' # comment\r\n x', 0, 14), 13)
        self.assertEqual(owner.skip_trivia('# end', 0, 5), 5)
        self.assertEqual(owner.decode_key('"general" . \'im.port\''), ('general', 'im.port'))
        values = ['quote" slash\\ newline\n tab\t del\x7f control\x01 caf\u00e9',
                  ['one', 'two'], {'a.b': '#aabbcc', 'quote"': '#112233'}]
        for value in values:
            self.assertEqual(tomllib.loads('value = ' + owner.encode_value(value))['value'], value)
        for value in (1, True, [1], {'nested': {}}):
            with self.assertRaises(ValueError):
                owner.encode_value(value)

    def test_typed_semantic_comparison_and_independent_expected_delta(self):
        original = tomllib.loads('date = 2026-12-13\ntime = 12:03:04\nx = nan\ny = [nan]\n')
        expected = owner.expected_set(original, ('general', 'import'), ['theme'])
        self.assertNotIn('general', original)
        self.assertTrue(owner.semantic_equal(original, tomllib.loads(
            'date = 2026-12-13\ntime = 12:03:04\nx = nan\ny = [nan]\n')))
        self.assertEqual(expected['general']['import'], ['theme'])
        for left, right in ((1, True), (1, 1.0), ([1], [1, 2]), ({'a': 1}, {'b': 1})):
            self.assertFalse(owner.semantic_equal(left, right))
        with self.assertRaises(ValueError):
            owner.expected_set({'general': []}, ('general', 'import'), [])

    def test_disjoint_edit_order_and_overlap_rejection(self):
        self.assertEqual(owner.apply_edits('abcdef', [
            (owner.Span(4, 6), 'Z'), (owner.Span(0, 1), 'X')]), 'XbcdZ')
        for edits in ([(owner.Span(0, 3), ''), (owner.Span(2, 4), '')],
                      [(owner.Span(0, 0), 'a'), (owner.Span(0, 0), 'b')],
                      [(owner.Span(-1, 0), '')], [(owner.Span(0, 7), '')]):
            with self.assertRaises(ValueError):
                owner.apply_edits('abcdef', edits)

    def test_only_real_assignments_and_headers_are_indexed(self):
        source = ('# [general]\ntext = """\n[general]\nimport = ["fake"]\n"""\n'
                  "literal = '''\n[flavor]\ndark = 'fake'\n'''\n"
                  'array = ["[general]", { theme = "nested" }]\n'
                  '[real]\nvalue = 1\n')
        document = owner.Document(source)
        self.assertEqual(set(document.assignments), {('text',), ('literal',), ('array',), ('real', 'value')})
        self.assertEqual([path for path, span in document.headers], [('real',)])
        result = document.set_value(('theme',), 'noctalia')
        self.assertTrue(result.endswith(source))
        self.assertEqual(tomllib.loads(result)['theme'], 'noctalia')

    def test_inline_and_dotted_parents_preserve_unrelated_source(self):
        cases = [
            ('"flavor" = { dark = "old", extra = "keep" } # tail\n',
             '"flavor" = { dark = "new", extra = "keep" } # tail\n'),
            ('flavor.dark = "old" # tail\n', 'flavor.dark = "new" # tail\n'),
            ('["flavor"]\r\ndark = "old" # tail\r\n',
             '["flavor"]\r\ndark = "new" # tail\r\n'),
            ('flavor = { dark = "old", nested = { value = "keep" } }\n',
             'flavor = { dark = "new", nested = { value = "keep" } }\n'),
        ]
        for before, after in cases:
            with self.subTest(before=before):
                self.assertEqual(owner.Document(before).set_value(('flavor', 'dark'), 'new'), after)
                with_light = owner.Document(after).set_value(('flavor', 'light'), 'new')
                expected = owner.expected_set(tomllib.loads(after), ('flavor', 'light'), 'new')
                self.assertEqual(tomllib.loads(with_light), expected)
                self.assertEqual(owner.Document(with_light).set_value(('flavor', 'light'), 'new'), with_light)
        empty = owner.Document('flavor = {}\n').set_value(('flavor', 'dark'), 'new')
        self.assertEqual(tomllib.loads(empty), {'flavor': {'dark': 'new'}})

    def test_missing_targets_use_existing_ancestor_without_duplicate_tables(self):
        for source in ('', '# comment', '[flavor]', '[flavor]\nextra = "keep"\n',
                       'flavor.extra = "keep"\n', '[flavor.child]\nextra = "keep"\n',
                       'flavor = { nested = { extra = "keep" } }\n'):
            with self.subTest(source=source):
                result = owner.Document(source).set_value(('flavor', 'dark'), 'noctalia')
                expected = owner.expected_set(tomllib.loads(source), ('flavor', 'dark'), 'noctalia')
                self.assertEqual(tomllib.loads(result), expected)
        source = '[other]\r\ntheme = "keep"\r\n'
        result = owner.Document(source).set_value(('theme',), 'noctalia')
        self.assertEqual(result, '"theme" = "noctalia"\r\n' + source)

    def test_arrays_of_tables_never_alias_application_root(self):
        source = ('[[jobs]]\ntheme = "one"\n[jobs.flavor]\ndark = "one"\n'
                  '[[jobs.children]]\ntheme = "child"\n'
                  '[[jobs]]\ntheme = "two"\n[jobs.flavor]\ndark = "two"\n'
                  '[[jobs.children]]\ntheme = "second child"\n')
        document = owner.Document(source)
        self.assertIn(('jobs', 0, 'flavor', 'dark'), document.assignments)
        self.assertIn(('jobs', 1, 'flavor', 'dark'), document.assignments)
        self.assertIn(('jobs', 1, 'children', 0, 'theme'), document.assignments)
        result = document.set_value(('flavor', 'dark'), 'noctalia')
        self.assertTrue(result.endswith(source))
        self.assertEqual(tomllib.loads(result)['jobs'], tomllib.loads(source)['jobs'])

    def test_invalid_input_and_non_table_parents_are_rejected(self):
        for source in ('x = [', 'x = 1\nx = 2', 'flavor = { dark = "x", dark = "y" }'):
            with self.assertRaises(ValueError):
                owner.Document(source)
        with self.assertRaises(ValueError):
            owner.Document('flavor = "mine"').set_value(('flavor', 'dark'), 'noctalia')
        with self.assertRaises(ValueError):
            owner.Document('[flavor]\ndark = "mine"').set_value(('flavor',), {'dark': 'new'})
        for path in ((), (1,)):
            with self.assertRaises(ValueError):
                owner.Document('').set_value(path, 'new')


class PreservingContainers(unittest.TestCase):
    def test_value_lookup_and_complete_candidate_validation(self):
        self.assertEqual(owner.value_at({'a': {'b': 2}}, ('a', 'b')), 2)
        self.assertEqual(owner.value_at({}, ('a', 'b'), 'absent'), 'absent')
        with self.assertRaises(ValueError):
            owner.value_at({'a': []}, ('a', 'b'))
        self.assertEqual(owner.validate_candidate('x=nan', {'x': float('nan')}), 'x=nan')
        for candidate in ('x=1', 'x=nan\ny=1', 'x=['):
            with self.assertRaises(ValueError):
                owner.validate_candidate(candidate, {'x': float('nan')})

    def test_array_tokens_separators_and_comment_preserving_append(self):
        source = '["a", # one\n \'b\' # two\n]'
        span = owner.Span(0, len(source))
        items = owner.string_array_items(source, span)
        self.assertEqual([source[token.start:token.end] for token, comma in items], ['"a"', "'b'"])
        self.assertEqual(source[items[0][1]], ',')
        self.assertIsNone(items[1][1])
        edits = owner.append_array_edits(source, span, items, 'new', '\n')
        result = owner.apply_edits(source, edits)
        self.assertEqual(tomllib.loads('x=' + result)['x'], ['a', 'b', 'new'])
        self.assertIn('# one\n', result)
        self.assertIn('# two\n', result)
        for invalid in ('{}', '[1]', '["a" "b"]'):
            with self.assertRaises(ValueError):
                owner.string_array_items(invalid, owner.Span(0, len(invalid)))

    def test_array_entry_deduplication_preserves_unowned_tokens_and_comments(self):
        source = ('general.import = [\n'
                  ' "keep", # keep first\n'
                  ' \'legacy\', # normalize here\n'
                  ' "owned", # drop duplicate only\n'
                  ' "keep", # keep duplicate user entry\n'
                  ' "owned" # keep this comment too\n]\n')
        result = owner.Document(source).ensure_string_entry(('general', 'import'), 'owned', ('legacy',))
        self.assertEqual(tomllib.loads(result)['general']['import'], ['keep', 'owned', 'keep'])
        for line in (' "keep", # keep first\n', ' "keep", # keep duplicate user entry\n',
                     '# normalize here\n', '# drop duplicate only\n', '# keep this comment too\n'):
            self.assertIn(line, result)
        self.assertEqual(owner.Document(result).ensure_string_entry(
            ('general', 'import'), 'owned', ('legacy',)), result)

    def test_inline_member_removal_composes_adjacent_and_final_members(self):
        source = 'palettes = { noctalia.a = "a", other = { x = "keep" }, noctalia.b = "b" }\n'
        document = owner.Document(source)
        members = [document.assignments[path] for path in (
            ('palettes', 'noctalia', 'a'), ('palettes', 'other'), ('palettes', 'noctalia', 'b'))]
        for removed in ({members[0].path}, {members[2].path},
                        {members[0].path, members[2].path}, {member.path for member in members}):
            result = owner.apply_edits(source, owner.inline_removal_edits(source, members, removed))
            expected = tomllib.loads(source)['palettes']
            for path in removed:
                if path[1] == 'other':
                    del expected['other']
                else:
                    del expected['noctalia'][path[2]]
            if 'noctalia' in expected and not expected['noctalia']:
                del expected['noctalia']
            self.assertEqual(tomllib.loads(result), {'palettes': expected})

    def test_map_replacement_handles_every_declaration_owner(self):
        sources = [
            '',
            '[palettes.noctalia]\nred = "old" # old color comment\n',
            '["palettes"."noctalia"]\nred = "old"\n',
            'palettes.noctalia.red = "old"\n',
            'palettes.noctalia = { red = "old" }\n',
            'palettes = { noctalia = { red = "old" }, other = { red = "keep" } }\n',
            'palettes = { noctalia.red = "old", other = { red = "keep" }, noctalia.blue = "old" }\n',
            '[palettes]\nnoctalia.red = "old"\nnoctalia.blue = "old"\n',
            '[palettes.noctalia.nested]\nred = "old"\n',
            '[[palettes.noctalia.old]]\nred = "old"\n[[palettes.noctalia.old]]\nred = "older"\n',
            '[palettes.noctalia]\nnested = { old = { red = "old" } }\n',
            'palettes.noctalia = "old"\n',
            '[[palettes.noctalia]]\nred = "old"\n',
        ]
        palette = {'red': '#123456', 'a.b': '#abcdef'}
        for source in sources:
            with self.subTest(source=source):
                unrelated = '[module]\nformat = "[palettes.noctalia]" # keep\n'
                before = source + unrelated
                expected = owner.expected_set(tomllib.loads(before), ('palettes', 'noctalia'), palette)
                result = owner.Document(before).set_string_map(('palettes', 'noctalia'), palette)
                self.assertEqual(tomllib.loads(result), expected)
                self.assertIn(unrelated, result)
                if '# old color comment' in source:
                    self.assertIn('# old color comment\n', result)
                self.assertEqual(owner.Document(result).set_string_map(('palettes', 'noctalia'), palette), result)
        for value in ([], {'red': 1}, {'nested': {}}):
            with self.assertRaises(ValueError):
                owner.Document('').set_string_map(('palettes', 'noctalia'), value)

    def test_map_declaration_removal_preserves_interleaved_tables(self):
        source = ('[palettes.noctalia]\nold = "one" # retain comment\n'
                  '[palettes.other]\nred = "keep"\n'
                  '[palettes.noctalia.child]\nold = "two"\n'
                  '[module]\nformat = "keep"\n')
        reduced = owner.Document(source).remove_map_members(('palettes', 'noctalia'))
        self.assertEqual(tomllib.loads(reduced), {
            'palettes': {'other': {'red': 'keep'}}, 'module': {'format': 'keep'}})
        self.assertIn('[palettes.other]\nred = "keep"\n', reduced)
        self.assertIn('# retain comment\n', reduced)


class ApplicationTransforms(unittest.TestCase):
    def test_alacritty_all_array_layouts_and_missing_ancestors(self):
        arrays = ('[]', '[ ]', '["one"]', '["one",]', '["one", "two"]',
                  '["one", "two", ]', '[\n]', '[\n # empty comment\n]',
                  '[\n "one"\n]', '[\n "one",\n]', '[\n "one", # first\n "two" # last\n]',
                  '[\n "one", # first\n "two", # last\n]', '[\n "one"]')
        for array in arrays:
            for prefix in ('[general]\nimport = ', 'general.import = ', '"general"."import" = '):
                with self.subTest(array=array, prefix=prefix):
                    source = prefix + array + ' # value tail\n[window]\nopacity = 0.9\n'
                    before = tomllib.loads(source)
                    result = owner.transform_alacritty(source)
                    expected = owner.expected_set(before, ('general', 'import'),
                                                  before['general']['import'] + [owner.ALACRITTY_THEME])
                    self.assertEqual(tomllib.loads(result), expected)
                    self.assertIn(' # value tail\n[window]\nopacity = 0.9\n', result)
                    self.assertEqual(owner.transform_alacritty(result), result)
        for source in ('', '[general]\nlive_config_reload = true\n',
                       'general = { import = ["one"], keep = true }\n',
                       'general = { keep = true }\n', 'general.keep = true\n'):
            result = owner.transform_alacritty(source)
            self.assertEqual(tomllib.loads(result)['general']['import'][-1], owner.ALACRITTY_THEME)
            self.assertEqual(owner.transform_alacritty(result), result)

    def test_alacritty_legacy_normalization_and_only_generated_deduplication(self):
        source = ('general.import = ["user", "themes/noctalia.toml", '
                  '"user", "~/.config/alacritty/themes/noctalia.toml", "themes/noctalia.toml"]\n'
                  'text = "themes/noctalia.toml" # unrelated\n')
        result = owner.transform_alacritty(source)
        self.assertEqual(tomllib.loads(result)['general']['import'], ['user', owner.ALACRITTY_THEME, 'user'])
        self.assertIn('text = "themes/noctalia.toml" # unrelated\n', result)
        for source in ('general.import = "mine"', 'general.import = [1]',
                       'general.import = ["mine", false]', 'general = []'):
            with self.assertRaises(ValueError):
                owner.transform_alacritty(source)

    def test_alacritty_literal_unicode_path_and_crlf_preservation(self):
        path = 'c:\\user\\caf\u00e9\\"theme".toml'
        source = '[general]\r\nimport = [\r\n "user", # keep\r\n]\r\n[window]\r\nx = 1\r\n'
        result = owner.transform_alacritty(source, path)
        self.assertEqual(tomllib.loads(result)['general']['import'], ['user', path])
        self.assertNotIn('\n', result.replace('\r\n', ''))
        self.assertIn(' "user", # keep\r\n', result)
        self.assertIn('[window]\r\nx = 1\r\n', result)
        self.assertEqual(owner.transform_alacritty(result, path), result)

    def test_yazi_each_authored_key_combination_and_parent_layout(self):
        for fields in ('', 'dark = "mine"\n', 'light = "mine"\n', 'dark = "mine"\nlight = "mine"\n'):
            source = '[flavor]\n' + fields + 'extra = "keep" # note\n[manager]\nshow_hidden = true\n'
            result = owner.transform_yazi(source)
            expected = owner.expected_set(tomllib.loads(source), ('flavor', 'dark'), 'noctalia')
            expected = owner.expected_set(expected, ('flavor', 'light'), 'noctalia')
            self.assertEqual(tomllib.loads(result), expected)
            self.assertIn('extra = "keep" # note\n[manager]\nshow_hidden = true\n', result)
            self.assertEqual(owner.transform_yazi(result), result)
        for source in ('', 'flavor.dark = "mine"\n', '"flavor"."light" = "mine"\n',
                       'flavor = { dark = "mine", extra = "keep" }\n', '[flavor.child]\nx = 1\n'):
            result = owner.transform_yazi(source)
            self.assertEqual(tomllib.loads(result)['flavor']['dark'], 'noctalia')
            self.assertEqual(tomllib.loads(result)['flavor']['light'], 'noctalia')
            self.assertEqual(owner.transform_yazi(result), result)

    def test_walker_changes_only_root_even_after_tables(self):
        nested = '[window]\ntheme = "keep" # local\n[[jobs]]\ntheme = "job"\n'
        for prefix in ('', 'theme = "mine" # root\n', '"theme" = "noctalia"\n'):
            source = prefix + nested
            result = owner.transform_walker(source)
            self.assertEqual(tomllib.loads(result), owner.expected_set(tomllib.loads(source), ('theme',), 'noctalia'))
            self.assertIn(nested, result)
            self.assertEqual(owner.transform_walker(result), result)

    def test_starship_generated_input_admission_and_legacy_markers(self):
        generated = '# generated\n[palettes.noctalia]\nred = "#123456"\n'
        self.assertEqual(owner.starship_palette(generated), {'red': '#123456'})
        self.assertEqual(owner.starship_palette('palette="ignored"\n' + generated), {'red': '#123456'})
        for invalid in (None, '', '[palettes.noctalia', '[palettes.other]\nred="x"',
                        '[palettes.noctalia]\nred = 1', '[palettes.noctalia]\nred = {}'):
            with self.assertRaises(ValueError):
                owner.starship_palette(invalid)
            with self.assertRaises(ValueError):
                owner.transform_starship('palette = "mine"\n', invalid)
        begin, end = owner.STARSHIP_MARKERS
        source = ('palette = "old" # root\n' + begin + '\n[palettes.noctalia]\nred="old"\n' + end + '\n'
                  '[palettes.personal]\nred = "keep" # authored\n[module]\npalette = "local"\n')
        owner.validate_starship_markers(owner.Document(source))
        result = owner.transform_starship(source, generated)
        self.assertEqual(tomllib.loads(result), owner.expected_set(
            owner.expected_set(tomllib.loads(source), ('palettes', 'noctalia'), {'red': '#123456'}),
            ('palette',), 'noctalia'))
        self.assertIn('[palettes.personal]\nred = "keep" # authored\n[module]\npalette = "local"\n', result)
        self.assertIn(begin + '\n', result)
        self.assertIn(end + '\n', result)
        self.assertEqual(owner.transform_starship(result, generated), result)
        for malformed in (begin, end, end + '\n' + begin, begin + '\n' + begin + '\n' + end,
                          begin + '\n' + end + '\n' + begin + '\n' + end,
                          ' ' + begin + '\n' + end, 'x=1 ' + begin + '\n' + end):
            with self.assertRaises(ValueError):
                owner.transform_starship(malformed, generated)

    def test_starship_ignores_marker_text_in_values_and_preserves_typed_data(self):
        begin, end = owner.STARSHIP_MARKERS
        unrelated = ('text = """\n' + begin + '\n' + end + '\n"""\n'
                     "literal = '''\n[palettes.noctalia]\nred='fake'\n'''\n"
                     'date = 2026-12-13\ntime = 12:03:04\nnumber = nan\n'
                     'array = [\n # >>> NOCTALIA STARSHIP PALETTE >>>\n "keep"\n]\n')
        generated = '[palettes.noctalia]\nred = "#abcdef"\n'
        result = owner.transform_starship(unrelated, generated)
        self.assertIn(unrelated, result)
        expected = owner.expected_set(tomllib.loads(unrelated), ('palettes', 'noctalia'), {'red': '#abcdef'})
        expected = owner.expected_set(expected, ('palette',), 'noctalia')
        self.assertTrue(owner.semantic_equal(tomllib.loads(result), expected))
        self.assertEqual(owner.transform_starship(result, generated), result)

    def test_complete_app_noops_and_invalid_source(self):
        generated = '[palettes.noctalia]\nred = "#abcdef"\n'
        starship = 'palette = \'noctalia\' # keep spelling\n' + generated
        self.assertEqual(owner.transform_starship(starship, generated), starship)
        yazi = "[flavor]\ndark = 'noctalia' # dark\nlight = 'noctalia' # light\n"
        self.assertEqual(owner.transform_yazi(yazi), yazi)
        for source in ('x = [', 'x = 1\nx = 2'):
            for transform in (owner.transform_alacritty, owner.transform_yazi, owner.transform_walker):
                with self.assertRaises(ValueError):
                    transform(source)
            with self.assertRaises(ValueError):
                owner.transform_starship(source, generated)


class FilePublication(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = tempfile.TemporaryDirectory(prefix='toml-preservation-', dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.target = self.root / 'config.toml'
        self.original = b'# caf\xc3\xa9\r\ntheme = "mine" # root\r\n[window]\r\ntheme = "local"\r\n'
        self.target.write_bytes(self.original)

    def assert_no_staging(self):
        self.assertEqual(list(self.root.rglob('.atmosphera-toml-*')), [])

    def test_identity_and_capture_include_bytes_mode_and_every_link(self):
        self.target.chmod(0o640)
        intermediate = self.root / 'intermediate'
        intermediate.symlink_to(self.target.name)
        link = self.root / 'linked'
        link.symlink_to(intermediate.name)
        captured = owner.capture_file(link)
        self.assertEqual(captured.destination, self.target)
        self.assertEqual(captured.content, self.original)
        self.assertEqual(stat.S_IMODE(captured.identity[2]), 0o640)
        self.assertEqual(captured.identity, owner.stat_identity(self.target.stat()))
        self.assertEqual(owner.stat_identity(self.root.stat()),
                         (self.root.stat().st_dev, self.root.stat().st_ino, self.root.stat().st_mode))
        links = [(path, target) for path, identity, target in captured.route if target is not None]
        self.assertEqual(links, [(link, intermediate.name), (intermediate, self.target.name)])
        owner.require_preimage(captured)
        self.target.write_bytes(b'theme="concurrent"\n')
        with self.assertRaises(ValueError):
            owner.require_preimage(captured)

    def test_route_resolves_relative_absolute_and_parent_directory_links(self):
        directory = self.root / 'directory'
        directory.mkdir()
        parent_link = self.root / 'parent-link'
        parent_link.symlink_to(directory, target_is_directory=True)
        link = directory / 'linked'
        link.symlink_to('../config.toml')
        path = parent_link / 'linked'
        destination, route = owner.capture_route(path)
        self.assertEqual(destination, self.target)
        self.assertEqual([entry[0] for entry in route if entry[2] is not None], [parent_link, link])
        relative = Path(os.path.relpath(path, Path.cwd()))
        self.assertEqual(owner.capture_file(relative).content, self.original)
        loop = self.root / 'loop'
        loop.symlink_to(loop.name)
        with self.assertRaises(OSError):
            owner.capture_route(loop)
        with self.assertRaises(NotADirectoryError):
            owner.capture_route(self.target / '..' / self.target.name)
        with self.assertRaises(FileNotFoundError):
            owner.capture_route(self.root / 'absent' / '..' / self.target.name)

    def test_absence_unreadable_and_special_files_are_distinct(self):
        missing = self.root / 'missing'
        with self.assertRaises(FileNotFoundError):
            owner.capture_file(missing)
        captured = owner.capture_file(missing, allow_missing=True)
        self.assertIsNone(captured.content)
        self.assertIsNone(captured.identity)
        with mock.patch.object(owner.os, 'open', side_effect=PermissionError('denied')):
            with self.assertRaises(PermissionError):
                owner.capture_file(self.target, allow_missing=True)
        with self.assertRaises(ValueError):
            owner.capture_file(self.root, allow_missing=True)
        fifo = self.root / 'fifo'
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            owner.capture_file(fifo, allow_missing=True)

    def test_file_changed_between_route_and_open_is_rejected(self):
        real_open = owner.os.open

        def replace_before_open(path, flags, *args, **kwargs):
            replacement = self.root / 'replacement'
            replacement.write_bytes(self.original)
            replacement.replace(self.target)
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(owner.os, 'open', side_effect=replace_before_open):
            with self.assertRaises(ValueError):
                owner.capture_file(self.target)

    def test_edit_preserves_mode_symlink_bytes_and_noop_mtime(self):
        self.target.chmod(0o640)
        link = self.root / 'linked'
        link.symlink_to(self.target.name)
        link_before = link.lstat()
        self.assertTrue(owner.edit_file(link, owner.transform_walker))
        expected = owner.transform_walker(self.original.decode('utf-8')).encode('utf-8')
        self.assertEqual(self.target.read_bytes(), expected)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assertEqual(link.lstat().st_ino, link_before.st_ino)
        self.assertEqual(os.readlink(link), self.target.name)
        before = self.target.stat()
        self.assertFalse(owner.edit_file(link, owner.transform_walker))
        self.assertEqual(self.target.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(self.target.stat().st_ino, before.st_ino)
        self.assert_no_staging()

    def test_missing_admission_and_validated_parent_creation(self):
        missing = self.root / 'new' / 'nested' / 'config.toml'
        with self.assertRaises(FileNotFoundError):
            owner.edit_file(missing, owner.transform_walker)
        self.assertFalse(missing.parent.exists())
        self.assertTrue(owner.edit_file(missing, owner.transform_yazi, allow_missing=True))
        self.assertEqual(tomllib.loads(missing.read_text()), {
            'flavor': {'dark': 'noctalia', 'light': 'noctalia'}})
        self.assertEqual(stat.S_IMODE(missing.stat().st_mode), 0o600)
        self.assert_no_staging()
        dangling = self.root / 'dangling'
        destination = self.root / 'created-through-link'
        dangling.symlink_to(destination.name)
        self.assertTrue(owner.edit_file(dangling, owner.transform_alacritty, allow_missing=True))
        self.assertTrue(dangling.is_symlink())
        self.assertEqual(tomllib.loads(destination.read_text())['general']['import'], [owner.ALACRITTY_THEME])

    def test_parent_preparation_has_only_explicit_missing_directory_authority(self):
        target = self.root / 'new' / 'config.toml'
        captured = owner.capture_file(target, allow_missing=True)
        prepared = owner.prepare_parent(captured)
        self.assertTrue(target.parent.is_dir())
        self.assertFalse(target.exists())
        self.assertEqual(prepared, owner.capture_file(target, allow_missing=True))
        owner.require_preimage(prepared)
        race = self.root / 'race' / 'config.toml'
        captured = owner.capture_file(race, allow_missing=True)
        real_mkdir = owner.os.mkdir

        def concurrent_mkdir(path, *args, **kwargs):
            real_mkdir(path)
            return real_mkdir(path, *args, **kwargs)

        with mock.patch.object(owner.os, 'mkdir', side_effect=concurrent_mkdir):
            with self.assertRaises(FileExistsError):
                owner.prepare_parent(captured)
        self.assertFalse(race.exists())

    def test_invalid_source_candidate_or_generated_input_never_creates_parents(self):
        missing = self.root / 'not-created' / 'config.toml'

        def invalid_candidate(source):
            return 'invalid = ['

        def invalid_generated(source):
            return owner.transform_starship(source, None)

        for transform in (invalid_candidate, invalid_generated):
            with self.assertRaises(ValueError):
                owner.edit_file(missing, transform, allow_missing=True)
            self.assertFalse(missing.parent.exists())
            with self.assertRaises(ValueError):
                owner.edit_file(self.target, transform)
            self.assertEqual(self.target.read_bytes(), self.original)
        for invalid in (b'x=[', b'x="\xff"'):
            self.target.write_bytes(invalid)
            with self.assertRaises((ValueError, UnicodeError)):
                owner.edit_file(self.target, owner.transform_yazi)
            self.assertEqual(self.target.read_bytes(), invalid)
        self.assert_no_staging()

    def test_stale_bytes_and_same_bytes_new_inode_are_conflicts(self):
        for same_bytes in (False, True):
            self.target.write_bytes(self.original)
            concurrent = self.original if same_bytes else b'theme="concurrent"\n'

            def concurrent_transform(source):
                replacement = self.root / 'replacement'
                replacement.write_bytes(concurrent)
                replacement.replace(self.target)
                return owner.transform_walker(source)

            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(self.target, concurrent_transform)
            self.assertFalse(error.exception.attempted)
            self.assertEqual(self.target.read_bytes(), concurrent)
            self.assert_no_staging()

    def test_changed_link_or_parent_is_a_conflict(self):
        alternative = self.root / 'alternative'
        alternative.write_bytes(self.original)
        link = self.root / 'linked'
        link.symlink_to(self.target.name)

        def retarget_link(source):
            link.unlink()
            link.symlink_to(alternative.name)
            return owner.transform_walker(source)

        with self.assertRaises(owner.PublicationError):
            owner.edit_file(link, retarget_link)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(alternative.read_bytes(), self.original)
        directory = self.root / 'parent'
        directory.mkdir()
        child = directory / 'config.toml'
        child.write_bytes(self.original)
        moved = self.root / 'old-parent'

        def replace_parent(source):
            directory.rename(moved)
            directory.mkdir()
            child.write_bytes(self.original)
            return owner.transform_walker(source)

        with self.assertRaises(owner.PublicationError):
            owner.edit_file(child, replace_parent)
        self.assertEqual(child.read_bytes(), self.original)
        self.assertEqual((moved / child.name).read_bytes(), self.original)
        self.assert_no_staging()

    def test_noop_still_rejects_concurrent_change(self):
        def changed_noop(source):
            self.target.write_bytes(b'theme="concurrent"\n')
            return source

        with self.assertRaises(ValueError):
            owner.edit_file(self.target, changed_noop)
        self.assertEqual(self.target.read_bytes(), b'theme="concurrent"\n')

    def test_replaced_intermediate_link_to_same_target_is_a_conflict(self):
        middle = self.root / 'middle'
        middle.symlink_to(self.target.name)
        link = self.root / 'linked'
        link.symlink_to(middle.name)

        def replace_middle(source):
            replacement = self.root / 'replacement-link'
            replacement.symlink_to(self.target.name)
            replacement.replace(middle)
            return owner.transform_walker(source)

        with self.assertRaises(owner.PublicationError):
            owner.edit_file(link, replace_middle)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertTrue(link.is_symlink())
        self.assertTrue(middle.is_symlink())
        self.assert_no_staging()

    def test_stage_validates_flushes_and_preserves_mode_without_live_mutation(self):
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, directory)
        staged = owner.stage_file(directory, b'theme="new"\n', 0o640)
        descriptor = staged.descriptor
        self.assertEqual((self.root / staged.name).read_bytes(), b'theme="new"\n')
        self.assertEqual(owner.descriptor_bytes(descriptor), b'theme="new"\n')
        self.assertEqual(stat.S_IMODE((self.root / staged.name).stat().st_mode), 0o640)
        self.assertEqual(self.target.read_bytes(), self.original)
        staged.validate()
        self.assertEqual(owner.release_stage(staged), [])
        self.assert_stage_closed(staged, descriptor)
        staged.close()
        with self.assertRaises(ValueError):
            owner.stage_file(directory, b'invalid=[', 0o600)
        self.assert_no_staging()

    def test_staging_collision_never_overwrites_or_cleans_foreign_file(self):
        foreign = self.root / '.atmosphera-toml-foreign'
        foreign.write_bytes(b'owned by another writer')
        with mock.patch.object(owner.secrets, 'token_hex', side_effect=['foreign', 'ours']):
            self.assertTrue(owner.edit_file(self.target, owner.transform_walker))
        self.assertEqual(foreign.read_bytes(), b'owned by another writer')
        self.assertFalse((self.root / '.atmosphera-toml-ours').exists())

    def test_cleanup_failure_is_reported_and_foreign_files_are_untouched(self):
        foreign = self.root / 'foreign'
        foreign.write_bytes(b'keep')
        with mock.patch.object(owner.os, 'replace', side_effect=OSError('replace failed')):
            with mock.patch.object(owner.os, 'unlink', side_effect=OSError('cleanup failed')):
                with self.assertRaises(owner.PublicationError) as error:
                    owner.edit_file(self.target, owner.transform_walker)
        self.assertIn('staging cleanup failed', str(error.exception))
        self.assertIn('replace failed', str(error.exception))
        self.assertTrue(error.exception.attempted)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(foreign.read_bytes(), b'keep')
        self.assertEqual(len(list(self.root.glob('.atmosphera-toml-*'))), 1)

    def test_staging_and_replace_failures_preserve_live_bytes(self):
        for operation in ('open', 'fchmod', 'fsync', 'replace'):
            with self.subTest(operation=operation):
                if operation == 'open':
                    real_open = owner.os.open

                    def failed_stage(path, flags, *args, **kwargs):
                        if flags & os.O_CREAT:
                            raise OSError('stage creation failed')
                        return real_open(path, flags, *args, **kwargs)

                    failure = failed_stage
                else:
                    failure = OSError(operation + ' failed')
                with mock.patch.object(owner.os, operation, side_effect=failure):
                    with self.assertRaises(owner.PublicationError) as error:
                        owner.edit_file(self.target, owner.transform_walker)
                self.assertEqual(error.exception.attempted, operation == 'replace')
                self.assertEqual(self.target.read_bytes(), self.original)
                self.assert_no_staging()

    def test_recheck_after_staging_preserves_external_edit(self):
        real_stage = owner.stage_file

        def concurrent_stage(*args):
            name = real_stage(*args)
            self.target.write_bytes(b'theme="concurrent"\n')
            return name

        with mock.patch.object(owner, 'stage_file', side_effect=concurrent_stage):
            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(self.target, owner.transform_walker)
        self.assertFalse(error.exception.attempted)
        self.assertEqual(self.target.read_bytes(), b'theme="concurrent"\n')
        self.assert_no_staging()

    def test_recheck_after_reading_stage_preserves_external_edit(self):
        expected = b'theme="external save"\n'
        original_validate = owner.StagedFile.validate
        validations = 0

        def save_during_validation(staged, name=None):
            nonlocal validations
            result = original_validate(staged, name)
            validations += 1
            if validations == 2:
                self.target.write_bytes(expected)
            return result

        with mock.patch.object(owner.StagedFile, 'validate', new=save_during_validation):
            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(self.target, owner.transform_walker)
        self.assertFalse(error.exception.attempted)
        self.assertEqual(self.target.read_bytes(), expected)
        self.assert_no_staging()

    def test_partial_write_failure_cleans_owned_prefix(self):
        real_write = os.write
        real_fdopen = os.fdopen

        def partial_write(fd, data):
            if os.fstat(fd).st_size:
                raise OSError(errno.EFBIG, 'fixture size limit')
            return real_write(fd, data[:5])

        def mock_buffered_write(fd, mode, **kwargs):
            stream = real_fdopen(fd, mode, **kwargs)
            if mode == 'w+b':
                def fail_after_prefix(content):
                    partial_write(fd, content)
                    raise OSError(errno.EFBIG, 'fixture size limit')
                stream.write = fail_after_prefix
            return stream

        with mock.patch.object(owner.os, 'write', side_effect=partial_write):
            with mock.patch.object(owner.os, 'fdopen', side_effect=mock_buffered_write):
                with self.assertRaises(owner.PublicationError) as error:
                    owner.edit_file(self.target, owner.transform_walker)
        self.assertFalse(error.exception.attempted)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_no_staging()

    def test_replacement_keeps_access_acl(self):
        subprocess.run(['setfacl', '-m', 'u:65534:r--', self.target], check=True)
        expected = os.getxattr(self.target, 'system.posix_acl_access')
        self.assertTrue(owner.edit_file(self.target, owner.transform_walker))
        self.assertEqual(os.getxattr(self.target, 'system.posix_acl_access'), expected)
        self.assert_no_staging()

    def test_replacement_does_not_gain_a_parent_default_acl(self):
        self.target.chmod(0o640)
        subprocess.run(['setfacl', '-m', 'd:u:65534:r--', self.root], check=True)
        self.assertTrue(owner.edit_file(self.target, owner.transform_walker))
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assertNotIn('system.posix_acl_access', os.listxattr(self.target))

    def test_inherited_acl_is_removed_before_stage_mode_exposes_content(self):
        self.target.chmod(0o640)
        subprocess.run(['setfacl', '-m', 'd:u:65534:r--', self.root], check=True)
        chmod = os.fchmod

        def inspect_at_chmod(fd, mode):
            chmod(fd, mode)
            self.assertNotIn('system.posix_acl_access', os.listxattr(fd))

        with mock.patch.object(owner.os, 'fchmod', side_effect=inspect_at_chmod):
            self.assertTrue(owner.edit_file(self.target, owner.transform_walker))
        self.assert_no_staging()

    def test_create_race_is_atomic_no_clobber_even_after_preimage_check(self):
        target = self.root / 'new.toml'
        real_link = owner.os.link

        def concurrent_create(*args, **kwargs):
            target.write_bytes(b'theme="concurrent"\n')
            return real_link(*args, **kwargs)

        with mock.patch.object(owner.os, 'link', side_effect=concurrent_create):
            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(target, owner.transform_yazi, allow_missing=True)
        self.assertTrue(error.exception.attempted)
        self.assertEqual(target.read_bytes(), b'theme="concurrent"\n')
        self.assert_no_staging()

    def test_directory_sync_failure_reports_uncertainty_without_rollback(self):
        real_fsync = owner.os.fsync

        def fail_directory_sync(descriptor):
            if stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError('directory sync failed')
            return real_fsync(descriptor)

        with mock.patch.object(owner.os, 'fsync', side_effect=fail_directory_sync):
            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(self.target, owner.transform_walker)
        self.assertTrue(error.exception.attempted)
        self.assertIn('publication may have occurred', str(error.exception))
        self.assertEqual(tomllib.loads(self.target.read_text())['theme'], 'noctalia')
        self.assert_no_staging()

    def test_detached_parent_during_replace_does_not_report_success(self):
        directory = self.root / 'parent'
        directory.mkdir()
        target = directory / 'config.toml'
        target.write_bytes(self.original)
        detached = self.root / 'detached'
        real_replace = owner.os.replace

        def detach_before_replace(*args, **kwargs):
            directory.rename(detached)
            directory.mkdir()
            target.write_bytes(self.original)
            return real_replace(*args, **kwargs)

        with mock.patch.object(owner.os, 'replace', side_effect=detach_before_replace):
            with self.assertRaises(owner.PublicationError) as error:
                owner.edit_file(target, owner.transform_walker)
        self.assertTrue(error.exception.attempted)
        self.assertEqual(target.read_bytes(), self.original)
        self.assertEqual(tomllib.loads((detached / target.name).read_text())['theme'], 'noctalia')
        self.assert_no_staging()

    def assert_stage_closed(self, staged, descriptor):
        self.assertIsNone(staged.descriptor)
        with self.assertRaises(OSError) as error:
            os.fstat(descriptor)
        self.assertEqual(error.exception.errno, errno.EBADF)

    def test_changed_stage_before_publication_retains_live_bytes_and_foreign_stage(self):
        real_stage = owner.stage_file
        for change in ('foreign', 'identical-foreign', 'content', 'mode', 'missing'):
            with self.subTest(change=change):
                observed = []

                def change_stage(*args):
                    staged = real_stage(*args)
                    observed.append((staged, staged.descriptor))
                    path = self.root / staged.name
                    if change in ('foreign', 'identical-foreign'):
                        replacement = self.root / 'replacement-stage'
                        replacement.write_bytes(staged.content if change == 'identical-foreign'
                                                else b'theme="foreign"\n')
                        replacement.chmod(staged.mode)
                        replacement.replace(path)
                    elif change == 'content':
                        path.write_bytes(b'theme="edited"\n')
                    elif change == 'mode':
                        path.chmod(0o400)
                    else:
                        path.unlink()
                    return staged

                with mock.patch.object(owner, 'stage_file', side_effect=change_stage):
                    with mock.patch.object(owner.os, 'replace', wraps=os.replace) as publish:
                        with self.assertRaises(owner.PublicationError) as error:
                            owner.edit_file(self.target, owner.transform_walker)
                # The mock sees the deliberate replacement, but never live publication.
                self.assertFalse(any(call.args[1] == self.target.name
                                     for call in publish.call_args_list))
                self.assertFalse(error.exception.attempted)
                self.assertIn('staging cleanup failed', str(error.exception))
                self.assertEqual(self.target.read_bytes(), self.original)
                staged, descriptor = observed[0]
                self.assert_stage_closed(staged, descriptor)
                path = self.root / staged.name
                if change == 'missing':
                    self.assertFalse(path.exists())
                else:
                    self.assertTrue(path.exists())
                    if change in ('foreign', 'content'):
                        expected = b'theme="foreign"\n' if change == 'foreign' else b'theme="edited"\n'
                        self.assertEqual(path.read_bytes(), expected)
                    if change == 'identical-foreign':
                        self.assertEqual(path.read_bytes(), staged.content)
                        self.assertNotEqual((path.stat().st_dev, path.stat().st_ino), staged.identity)
                    path.unlink()

    def test_foreign_stage_before_cleanup_is_retained_with_primary_diagnostics(self):
        real_stage = owner.stage_file
        observed = []

        def remember_stage(*args):
            staged = real_stage(*args)
            observed.append((staged, staged.descriptor))
            return staged

        # Path.rename avoids reentering the publication replace mock.
        def substitute_with_rename(source, destination, **kwargs):
            replacement = self.root / 'foreign-stage'
            replacement.write_bytes(b'foreign cleanup owner')
            replacement.rename(self.root / source)
            raise OSError('primary replace failure')

        with mock.patch.object(owner, 'stage_file', side_effect=remember_stage):
            with mock.patch.object(owner.os, 'replace', side_effect=substitute_with_rename):
                with self.assertRaises(owner.PublicationError) as error:
                    owner.edit_file(self.target, owner.transform_walker)
        self.assertTrue(error.exception.attempted)
        self.assertIn('primary replace failure', str(error.exception))
        self.assertIn('staging cleanup failed', str(error.exception))
        self.assertEqual(self.target.read_bytes(), self.original)
        staged, descriptor = observed[0]
        self.assertEqual((self.root / staged.name).read_bytes(), b'foreign cleanup owner')
        self.assert_stage_closed(staged, descriptor)

    def test_foreign_stage_reappearing_after_replace_is_retained(self):
        real_stage = owner.stage_file
        real_replace = owner.os.replace
        observed = []

        def remember_stage(*args):
            staged = real_stage(*args)
            observed.append((staged, staged.descriptor))
            return staged

        def replace_then_recreate_stage(source, destination, **kwargs):
            real_replace(source, destination, **kwargs)
            (self.root / source).write_bytes(b'foreign reappeared stage')

        with mock.patch.object(owner, 'stage_file', side_effect=remember_stage):
            with mock.patch.object(owner.os, 'replace', side_effect=replace_then_recreate_stage):
                with self.assertRaises(owner.PublicationError) as error:
                    owner.edit_file(self.target, owner.transform_walker)
        staged, descriptor = observed[0]
        self.assertTrue(error.exception.attempted)
        self.assertIn('staging cleanup failed', str(error.exception))
        self.assertEqual(self.target.read_bytes(), staged.content)
        self.assertEqual((self.root / staged.name).read_bytes(), b'foreign reappeared stage')
        self.assert_stage_closed(staged, descriptor)

    def test_identical_foreign_destination_after_replace_is_uncertain_not_success(self):
        real_stage = owner.stage_file
        real_replace = owner.os.replace
        observed = []

        def remember_stage(*args):
            staged = real_stage(*args)
            observed.append((staged, staged.descriptor))
            return staged

        def substitute_destination(*args, **kwargs):
            real_replace(*args, **kwargs)
            replacement = self.root / 'foreign-destination'
            replacement.write_bytes(self.target.read_bytes())
            replacement.chmod(self.target.stat().st_mode)
            replacement.rename(self.target)

        with mock.patch.object(owner, 'stage_file', side_effect=remember_stage):
            with mock.patch.object(owner.os, 'replace', side_effect=substitute_destination):
                with self.assertRaises(owner.PublicationError) as error:
                    owner.edit_file(self.target, owner.transform_walker)
        self.assertTrue(error.exception.attempted)
        self.assertIn('publication may have occurred', str(error.exception))
        staged, descriptor = observed[0]
        self.assertEqual(self.target.read_bytes(), staged.content)
        self.assertNotEqual((self.target.stat().st_dev, self.target.stat().st_ino), staged.identity)
        self.assert_stage_closed(staged, descriptor)
        self.assert_no_staging()

    def test_success_publishes_exact_retained_inode_for_replace_and_initial_link(self):
        real_stage = owner.stage_file
        for creating in (False, True):
            with self.subTest(creating=creating):
                target = self.root / 'new.toml' if creating else self.target
                observed = []

                def remember_stage(*args):
                    staged = real_stage(*args)
                    observed.append((staged, staged.descriptor))
                    return staged

                with mock.patch.object(owner, 'stage_file', side_effect=remember_stage):
                    self.assertTrue(owner.edit_file(target, owner.transform_yazi, allow_missing=creating))
                staged, descriptor = observed[0]
                info = target.stat()
                self.assertEqual((info.st_dev, info.st_ino), staged.identity)
                self.assertEqual(stat.S_IMODE(info.st_mode), staged.mode)
                self.assertEqual(info.st_nlink, 1)
                self.assertEqual(target.read_bytes(), staged.content)
                self.assert_stage_closed(staged, descriptor)
                self.assert_no_staging()

    def test_initial_stage_validation_failure_closes_descriptor(self):
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, directory)
        real_validate = owner.StagedFile.validate
        observed = []

        def fail_first_validation(staged, name=None):
            if not observed:
                observed.append((staged, staged.descriptor))
                raise ValueError('initial validation failed')
            return real_validate(staged, name)

        with mock.patch.object(owner.StagedFile, 'validate', new=fail_first_validation):
            with self.assertRaisesRegex(ValueError, 'initial validation failed'):
                owner.stage_file(directory, b'theme="new"\n', 0o600)
        self.assert_stage_closed(*observed[0])
        self.assert_no_staging()

    def test_validation_and_cleanup_failures_both_close_retained_descriptor(self):
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, directory)
        real_validate = owner.StagedFile.validate
        observed = []

        def edit_before_validation(staged, name=None):
            if not observed:
                observed.append((staged, staged.descriptor))
                (self.root / staged.name).write_bytes(b'concurrent stage edit')
            return real_validate(staged, name)

        with mock.patch.object(owner.StagedFile, 'validate', new=edit_before_validation):
            with self.assertRaises(owner.PublicationError) as error:
                owner.stage_file(directory, b'theme="new"\n', 0o600)
        self.assertFalse(error.exception.attempted)
        self.assertIn('staged content/identity conflict', str(error.exception))
        self.assertIn('staging cleanup failed', str(error.exception))
        staged, descriptor = observed[0]
        self.assertEqual((self.root / staged.name).read_bytes(), b'concurrent stage edit')
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_stage_closed(staged, descriptor)


class CommandIntegration(unittest.TestCase):
    def setUp(self):
        require_disk_backed_paths(os.environ.get('TMPDIR', ''))
        temporary = tempfile.TemporaryDirectory(prefix='toml-cli-', dir=os.environ['TMPDIR'])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / 'home caf\u00e9 "quote" $(touch INJECTED)'
        self.home.mkdir()
        self.paths = {
            'alacritty': self.home / '.config/alacritty/alacritty.toml',
            'yazi': self.home / '.config/yazi/theme.toml',
            'walker': self.home / '.config/walker/config.toml',
            'starship': self.home / '.config/starship.toml',
        }
        self.palette = self.home / '.cache/noctalia/starship-palette.toml'
        self.palette.parent.mkdir(parents=True)
        self.palette.write_bytes(b'[palettes.noctalia]\nred = "#123456"\n')
        self.unrelated = '# retain caf\u00e9\r\n[other]\r\ntheme = "local" # keep\r\n'
        # No inherited shell startup, Python path or user configuration environment.
        self.environment = {
            'HOME': str(self.home), 'TMPDIR': os.environ['TMPDIR'],
            'PATH': str(Path(sys.executable).parent) + os.pathsep + os.defpath,
            'PYTHONDONTWRITEBYTECODE': '1',
        }

    def write_config(self, app, source=None):
        path = self.paths[app]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((self.unrelated if source is None else source).encode('utf-8'))
        return path

    def run_command(self, app, *, hook=False, extra=(), environment=None):
        if hook:
            command = ['bash', str(HOOK), app]
        else:
            command = [sys.executable, str(CLI), app]
            if app == 'starship':
                command += ['--palette-file', str(self.palette)]
            command += list(extra) + ['--', str(self.paths[app])]
        return subprocess.run(command, cwd=self.root, env=environment or self.environment,
                              capture_output=True, text=True, timeout=30)

    def assert_application_result(self, app, path):
        source = path.read_bytes().decode('utf-8')
        self.assertIn(self.unrelated, source)
        expected = tomllib.loads(self.unrelated)
        if app == 'alacritty':
            expected['general'] = {'import': [owner.ALACRITTY_THEME]}
        elif app == 'yazi':
            expected['flavor'] = {'dark': 'noctalia', 'light': 'noctalia'}
        elif app == 'walker':
            expected['theme'] = 'noctalia'
        else:
            expected.update(palette='noctalia', palettes={'noctalia': {'red': '#123456'}})
        self.assertEqual(tomllib.loads(source), expected)
        self.assertFalse((self.root / 'INJECTED').exists())
        self.assertEqual(list(self.home.rglob('.atmosphera-toml-*')), [])

    def test_actual_cli_and_all_four_actual_hook_branches_preserve_and_noop(self):
        for hook in (False, True):
            for app in self.paths:
                with self.subTest(hook=hook, app=app):
                    path = self.write_config(app)
                    result = self.run_command(app, hook=hook)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assert_application_result(app, path)
                    before = owner.capture_file(path)
                    again = self.run_command(app, hook=hook)
                    self.assertEqual(again.returncode, 0, again.stderr)
                    self.assertEqual(owner.capture_file(path), before)

    def test_actual_cli_and_hooks_missing_file_admission(self):
        for hook in (False, True):
            for app, path in self.paths.items():
                with self.subTest(hook=hook, app=app):
                    if path.exists():
                        path.unlink()
                    result = self.run_command(app, hook=hook)
                    if app == 'walker':
                        self.assertNotEqual(result.returncode, 0)
                        self.assertFalse(path.exists())
                        self.assertFalse(path.parent.exists())
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        data = tomllib.loads(path.read_text())
                        if app == 'alacritty':
                            self.assertEqual(data, {'general': {'import': [owner.ALACRITTY_THEME]}})
                        elif app == 'yazi':
                            self.assertEqual(data, {'flavor': {'dark': 'noctalia', 'light': 'noctalia'}})
                        else:
                            self.assertEqual(data, {'palette': 'noctalia', 'palettes': {
                                'noctalia': {'red': '#123456'}}})

    def test_actual_cli_and_hooks_invalid_targets_retain_bytes(self):
        for hook in (False, True):
            for app in self.paths:
                with self.subTest(hook=hook, app=app):
                    path = self.write_config(app, 'invalid = [')
                    before = owner.capture_file(path)
                    result = self.run_command(app, hook=hook)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('Error applying', result.stderr)
                    self.assertEqual(owner.capture_file(path), before)

    def test_missing_malformed_or_non_string_starship_palette_never_mutates_target(self):
        for content in (None, b'invalid = [', b'[palettes.other]\nx="y"',
                        b'[palettes.noctalia]\nred=1', b'\xff'):
            for hook in (False, True):
                with self.subTest(content=content, hook=hook):
                    if self.palette.exists():
                        self.palette.unlink()
                    if content is not None:
                        self.palette.write_bytes(content)
                    path = self.write_config('starship')
                    before = owner.capture_file(path)
                    result = self.run_command('starship', hook=hook)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(owner.capture_file(path), before)
                    path.unlink()
                    path.parent.rmdir()
                    result = self.run_command('starship', hook=hook)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(path.parent.exists())

    def test_cli_literal_custom_theme_path(self):
        path = self.write_config('alacritty')
        theme = '~/.config/caf\u00e9 "quote"/$(touch INJECTED).toml'
        result = self.run_command('alacritty', extra=('--theme-path', theme))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(tomllib.loads(path.read_text())['general']['import'], [theme])
        self.assertIn(self.unrelated, path.read_bytes().decode('utf-8'))
        self.assertFalse((self.root / 'INJECTED').exists())

    def test_hook_alacritty_reuses_absolute_import_before_user_override(self):
        absolute = self.home / '.config/alacritty/themes/noctalia.toml'
        source = '[general]\nimport = ' + json.dumps([str(absolute), 'override.toml'], ensure_ascii=False) + '\n'
        path = self.write_config('alacritty', source)
        before = path.stat()
        result = self.run_command('alacritty', hook=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_text(), source)
        self.assertEqual(path.stat().st_ino, before.st_ino)

    def test_hook_alacritty_preserves_bom_on_edit_and_noop(self):
        path = self.write_config('alacritty')
        path.write_bytes(BOM_UTF8 + b'[general]\nimport = ["themes/noctalia.toml"]\n')
        result = self.run_command('alacritty', hook=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        content = BOM_UTF8 + f'[general]\nimport = ["{owner.ALACRITTY_THEME}"]\n'.encode()
        self.assertEqual(path.read_bytes(), content)
        before = path.stat()
        again = self.run_command('alacritty', hook=True)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((path.stat().st_ino, path.read_bytes()), (before.st_ino, content))

    def test_starship_rejects_directory_syntax_for_regular_files(self):
        path = self.write_config('starship')
        target = path.with_name('real.toml')
        path.rename(target)
        before = target.read_bytes()
        for suffix in ('/', '/.'):
            with self.subTest(suffix=suffix, kind='path'):
                try:
                    result = self.run_command('starship',
                        environment=dict(self.environment, STARSHIP_CONFIG=str(target) + suffix), hook=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(target.read_bytes(), before)
                finally:
                    target.write_bytes(before)
            with self.subTest(suffix=suffix, kind='link'):
                path.symlink_to(target.name + suffix)
                try:
                    result = self.run_command('starship', hook=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(target.read_bytes(), before)
                finally:
                    path.unlink()
                    target.write_bytes(before)

    def test_hook_starship_lookup_order_override_and_symlink_preservation(self):
        standard = self.write_config('starship')
        nested = self.home / '.config/starship/starship.toml'
        nested.parent.mkdir()
        nested.write_bytes(self.unrelated.encode('utf-8'))
        custom = self.home / 'custom "name" $(touch INJECTED).toml'
        custom.symlink_to(nested)
        nested.chmod(0o640)
        environment = dict(self.environment, STARSHIP_CONFIG=str(custom))
        result = self.run_command('starship', hook=True, environment=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(custom.is_symlink())
        self.assertEqual(stat.S_IMODE(nested.stat().st_mode), 0o640)
        self.assert_application_result('starship', nested)
        self.assertEqual(standard.read_bytes(), self.unrelated.encode('utf-8'))
        nested.write_bytes(self.unrelated.encode('utf-8'))
        result = self.run_command('starship', hook=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_application_result('starship', standard)
        self.assertEqual(nested.read_bytes(), self.unrelated.encode('utf-8'))
        standard.unlink()
        result = self.run_command('starship', hook=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_application_result('starship', nested)
        self.assertFalse(standard.exists())

    def test_hook_resolves_its_source_through_symlink_from_other_directory(self):
        launcher = self.root / 'hook with spaces'
        launcher.symlink_to(HOOK)
        path = self.write_config('yazi')
        result = subprocess.run(['bash', str(launcher), 'yazi'], cwd=self.home,
                                env=self.environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_application_result('yazi', path)

    def test_cli_and_hook_starship_preserve_other_palettes_and_marker_comments(self):
        begin, end = owner.STARSHIP_MARKERS
        other = '[palettes.mine]\nred = "#abcdef" # keep mine\n'
        module = '[character]\nformat = "keep"\n'
        source = ('palette = "mine"\n' + begin + '\n'
                  '[palettes.noctalia]\nold = "#000000"\n' + end + '\n' + other + module)
        for hook in (False, True):
            with self.subTest(hook=hook):
                path = self.write_config('starship', source)
                result = self.run_command('starship', hook=hook)
                self.assertEqual(result.returncode, 0, result.stderr)
                after = path.read_text()
                self.assertEqual(tomllib.loads(after), {
                    'palette': 'noctalia', 'palettes': {
                        'mine': {'red': '#abcdef'}, 'noctalia': {'red': '#123456'}},
                    'character': {'format': 'keep'}})
                for retained in (begin, end, other, module):
                    self.assertIn(retained, after)
                self.write_config('starship', source.replace(end + '\n', ''))
                before = owner.capture_file(path)
                result = self.run_command('starship', hook=hook)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(owner.capture_file(path), before)

    def test_all_hooks_propagate_python_failure_status_without_mutation(self):
        binaries = self.root / 'bin'
        binaries.mkdir()
        python = binaries / 'python3'
        python.write_text('#!/bin/sh\nexit 23\n')
        python.chmod(0o700)
        environment = dict(self.environment, PATH=str(binaries) + os.pathsep + self.environment['PATH'])
        for app in self.paths:
            with self.subTest(app=app):
                path = self.write_config(app)
                before = owner.capture_file(path)
                result = self.run_command(app, hook=True, environment=environment)
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual(owner.capture_file(path), before)

    def test_apply_theme_validates_generated_input_before_edit_file(self):
        for palette in (None, self.root / 'missing', self.palette.parent):
            with self.subTest(palette=palette), mock.patch.object(cli, 'edit_file') as edit:
                with self.assertRaises((OSError, ValueError)):
                    cli.apply_theme('starship', self.paths['starship'], palette_file=palette)
                edit.assert_not_called()
        with mock.patch.object(cli, 'edit_file') as edit:
            with self.assertRaises(ValueError):
                cli.apply_theme('unknown', self.paths['starship'])
            edit.assert_not_called()
        for app in self.paths:
            with self.subTest(app=app):
                path = self.write_config(app)
                self.assertTrue(cli.apply_theme(app, path, palette_file=self.palette))
                self.assert_application_result(app, path)
                self.assertFalse(cli.apply_theme(app, path, palette_file=self.palette))

    def test_main_returns_status_for_usage_success_and_publication_uncertainty(self):
        for arguments, status in (([], 2), (['unknown'], 2), (['--help'], 0),
                                  (['starship', 'target'], 2)):
            with self.subTest(arguments=arguments), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(arguments), status)
        path = self.write_config('walker')
        self.assertEqual(cli.main(['walker', str(path)]), 0)
        for attempted in (False, True):
            error = owner.PublicationError('injected failure', attempted=attempted)
            output = io.StringIO()
            with mock.patch.object(cli, 'apply_theme', side_effect=error), redirect_stderr(output):
                self.assertEqual(cli.main(['walker', str(path)]), 1)
            self.assertIn(str(error), output.getvalue())


if __name__ == '__main__':
    unittest.main()
