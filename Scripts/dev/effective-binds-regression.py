#!/usr/bin/env python3
"""Guest-only structural regressions for the shared effective-bind contract.

Run with --source TREE --output FRESH_DISK_DIRECTORY. Native compositor/consumer
cases are separate: these fixtures exercise include/normalization/ownership
semantics without starting or modifying a desktop session.
"""
import argparse
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class Contract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=OUT / 'fixtures')
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def file(self, name, text):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def mango(self, text):
        root = self.file('config.conf', text)
        scan = M.Inventory([self.dir / 'atmosphera-input.conf'])
        scan.conf(root, 'mango', self.dir)
        return scan

    def niri(self, text):
        self.file('config.kdl', text)
        with patch.object(M, 'process_config', return_value=(self.dir / 'config.kdl', None)):
            return M.inventory('niri', self.dir)

    def hypr(self, text):
        scan = M.Inventory([self.dir / 'atmosphera-input.conf'])
        scan.conf(self.file('hyprland.conf', text), 'hypr')
        return scan

    def row(self, dispatcher='__lua', arg='123', submap='', **kw):
        return dict(modmask=8, key='space', dispatcher=dispatcher, arg=arg, submap=submap,
                    description='Input method: forged user description', **kw)

    def test_aliases_and_key_case(self):
        self.assertEqual(M.combo('CONTROL+mod1+SPACE'), 'Ctrl+Alt+space')
        self.assertEqual(M.combo('Win+Shift+Enter'), M.combo('SHIFT+MOD4+Return'))
        self.assertEqual(M.combo('Alt+Alt+Page_Up'), 'Alt+prior')

    def test_mango_eager_sources_mode_and_root_relative_path(self):
        self.file('nested/a.conf', 'keymode=resize\nsource=./b.conf\n')
        self.file('b.conf', 'bind=ALT,SPACE,spawn,root-file\nkeymode=common\n')
        self.file('nested/b.conf', 'bind=ALT,SPACE,spawn,WRONG\n')
        scan = self.mango('source=./nested/a.conf\nbind=Ctrl,space,spawn,after-source\n')
        self.assertFalse(scan.unknown)
        self.assertEqual([(e['mode'], e['action']) for e in scan.entries],
                         [('resize', 'spawn root-file'), ('common', 'spawn after-source')])
        self.assertEqual(scan.entries[0]['file'], str(self.dir / 'b.conf'))

    def test_mango_digit_keysyms_are_not_physical_codes(self):
        scan = self.mango('bind=SUPER,1,view,1\nbind=Alt,space,spawn,rofi -show drun\n')
        self.assertFalse(scan.unknown)
        self.assertEqual(scan.entries[0]['combo'], 'Super+1')

    def test_generated_empty_file_records_ambient_mode(self):
        self.file('atmosphera-input.conf', '')
        scan = self.mango('keymode=resize\nsource=./atmosphera-input.conf\nkeymode=default\n')
        self.assertEqual(scan.generated_modes, {'resize'})

    def test_mango_source_optional_missing_is_unknown(self):
        scan = self.mango('source-optional=./absent.conf\n')
        self.assertIn('cannot read', ';'.join(scan.unknown))

    def test_recursive_include_is_unknown_not_free(self):
        scan = self.mango('source=./config.conf\n')
        self.assertIn('recursive include', ';'.join(scan.unknown))

    def test_unreadable_include_is_unknown(self):
        target = self.file('private.conf', 'bind=Alt,space,spawn,private\n')
        target.chmod(0)
        try:
            scan = self.mango('source=./private.conf\n')
        finally:
            target.chmod(0o600)
        self.assertIn('cannot read', ';'.join(scan.unknown))

    def test_niri_positional_include_and_later_override(self):
        self.file('nested/a.kdl', 'include "b.kdl"\nbinds { Alt+Space { spawn "last"; }; }\n')
        self.file('nested/b.kdl', 'binds { Alt+Space { spawn "middle"; }; }\n')
        result = self.niri('binds { Alt+Space { spawn "first"; }; }\ninclude "nested/a.kdl"\n')
        self.assertFalse(result['unknown'])
        self.assertEqual(len(result['entries']), 1)
        self.assertIn('last', result['owners']['Alt+space'])
        self.assertIn('nested/a.kdl:2', result['owners']['Alt+space'])

    def test_niri_generated_does_not_hide_user_occupant(self):
        self.file('atmosphera-input.kdl', 'binds { Alt+Space { spawn "own"; }; }\n')
        result = self.niri('binds { Alt+Space { spawn "external"; }; }\ninclude "atmosphera-input.kdl"\n')
        self.assertIn('external', result['owners']['Alt+space'])
        self.assertNotIn('spawn "own"', result['owners']['Alt+space'])

    def test_niri_comments_disabled_nodes_and_multiline_strings(self):
        result = self.niri('''/* braces { and /* nested */ includes are ignored */
/-include "absent.kdl"
binds {
    /-Alt+Space { spawn "disabled"; }
    Alt+Return
    { spawn "https://example.test/{x}"; }
}
'''.replace('Alt+Return\n', 'Alt+Return \\\n'))
        self.assertFalse(result['unknown'])
        self.assertNotIn('Alt+space', result['owners'])
        self.assertIn('https://example.test/{x}', result['owners']['Alt+return'])

    def test_niri_mod_key_is_global_and_positional(self):
        result = self.niri('binds { Mod+Space { spawn "virtual"; }; Super+Space { spawn "super"; }; }\ninput { mod-key "Alt"; }\n')
        self.assertFalse(result['unknown'])
        self.assertIn('virtual', result['owners']['Alt+space'])
        self.assertIn('super', result['owners']['Super+space'])

    def test_niri_raw_strings_in_properties_and_includes(self):
        self.file('raw.kdl', 'binds { Alt+Space { spawn "raw-source"; }; }\n')
        result = self.niri('window-rule { match app-id=r#"^org\\.example$"#; }\ninclude r#"raw.kdl"#\n')
        self.assertFalse(result['unknown'])
        self.assertIn('raw-source', result['owners']['Alt+space'])

    def test_parse_niri_include(self):
        for text, path, optional in (
            ('include "plain.kdl"', 'plain.kdl', False),
            ('include optional=true "plain.kdl"', 'plain.kdl', True),
            ('include "optional"=true r#"raw.kdl"#', 'raw.kdl', True),
            ('include /-"ignored.kdl" /-"optional"=true "plain.kdl" optional=false', 'plain.kdl', False),
            ('include "contains=sign.kdl"', 'contains=sign.kdl', False),
        ):
            with self.subTest(text=text):
                _, args, _, _ = M.kdl_nodes(text)[0]
                self.assertEqual(M.parse_niri_include(args), (Path(path), optional))
        for text in ('include optional=true', 'include 5', 'include "a" "b"', 'include "a" optional="true"',
                     'include "a" optional=1', 'include "a" optional=', 'include "a" /-'):
            with self.subTest(text=text):
                _, args, _, _ = M.kdl_nodes(text)[0]
                with self.assertRaises(ValueError):
                    M.parse_niri_include(args)
        _, args, _, _ = M.kdl_nodes('include "a" future="value"')[0]
        with self.assertRaises(ValueError):
            M.parse_niri_include(args)
        self.assertEqual(M.parse_niri_include(args, strict_properties=False), (Path('a'), False))

    def test_niri_missing_optional_include_is_complete_and_watched(self):
        target = str(self.dir / 'not-yet' / 'nested' / 'absent.kdl')
        result = self.niri('include optional=true "not-yet/nested/absent.kdl"\n')
        self.assertFalse(result['unknown'])
        self.assertIn(target, result['watch']['files'])
        self.assertIn(str(self.dir), result['watch']['dirs'])

    def test_niri_relative_include_follows_the_link_not_its_target(self):
        self.file('store/shared.kdl', 'include optional=true "keys.kdl"\n')
        self.file('linked/keys.kdl', 'binds { Alt+Space { spawn "beside-the-link"; }; }\n')
        (self.dir / 'linked/shared.kdl').symlink_to(self.dir / 'store/shared.kdl')
        result = self.niri('include "linked/shared.kdl"\n')
        self.assertFalse(result['unknown'])
        self.assertIn('beside-the-link', result['owners']['Alt+space'])

    def test_niri_relative_include_of_a_linked_root(self):
        self.file('store/config.kdl', 'include optional=true "keys.kdl"\n')
        self.file('keys.kdl', 'binds { Alt+Space { spawn "beside-the-link"; }; }\n')
        (self.dir / 'config.kdl').symlink_to(self.dir / 'store/config.kdl')
        with patch.object(M, 'process_config', return_value=(self.dir / 'config.kdl', None)):
            result = M.inventory('niri', self.dir)
        self.assertFalse(result['unknown'])
        self.assertIn('beside-the-link', result['owners']['Alt+space'])

    def test_resolve_niri_include(self):
        including = Path('/links/config.kdl')
        with patch.dict(os.environ, HOME='/home/someone'):
            for target, expected in (('a.kdl', '/links/a.kdl'), ('../b.kdl', '/links/../b.kdl'), ('/c.kdl', '/c.kdl'),
                                     ('~/d.kdl', '/home/someone/d.kdl'), ('~', '/home/someone'),
                                     ('~someone/e.kdl', '/links/~someone/e.kdl')):
                with self.subTest(target=target):
                    self.assertEqual(M.resolve_niri_include(including, Path(target)), Path(expected))

    def test_niri_home_directory_include_is_a_read_error(self):
        with patch.dict(os.environ, HOME=str(self.dir)):
            self.assertIn('cannot read', self.niri('include "~" optional=true\n')['unknown'])

    def test_niri_reads_existing_optional_include(self):
        self.file('opt.kdl', 'binds { Alt+Space { spawn "optional-source"; }; }\n')
        result = self.niri('include "optional"=true "opt.kdl"\n')
        self.assertFalse(result['unknown'])
        self.assertIn('optional-source', result['owners']['Alt+space'])

    def test_niri_unreadable_optional_include_is_unknown(self):
        target = self.file('private.kdl', 'prefer-no-csd\n')
        target.chmod(0)
        try:
            result = self.niri('include "private.kdl" optional=true\n')
        finally:
            target.chmod(0o600)
        self.assertIn('cannot read', result['unknown'])

    def test_niri_missing_recursive_and_invalid_are_unknown(self):
        self.file('invalid.kdl', 'binds {')
        (self.dir / 'directory.kdl').mkdir()
        for text in ('include "absent.kdl"', 'include "absent.kdl" optional=false',
                     'include "config.kdl"', 'include "config.kdl" optional=true',
                     'include "invalid.kdl" optional=true', 'include "directory.kdl" optional=true',
                     'include "absent.kdl" typo=true', 'binds {', 'binds {}\nbinds {}\n'):
            with self.subTest(text=text):
                self.assertTrue(self.niri(text)['unknown'])

    def test_hypr_static_variables_sources_submaps_unbind(self):
        self.file('keys.conf', 'bindd=$main,SPACE,Title,exec,rofi -show drun\n')
        scan = self.hypr('$main=MOD1\nsource=./keys.conf\nsubmap=resize\nbind=ALT,space,exec,resize\nunbind=ALT,space\nsubmap=reset\n')
        self.assertFalse(scan.unknown)
        self.assertEqual(len(scan.entries), 1)
        self.assertEqual(scan.entries[0]['action'], 'exec rofi -show drun')
        self.assertIn('keys.conf:1', M.diagnostic(scan.entries[0]))

    def test_hypr_static_glob_new_files_and_unknowns(self):
        self.file('keys/a.conf', 'bind=ALT,space,exec,a\n')
        root = self.file('hyprland.conf', 'source=./keys/*.conf\n')
        scan = M.Inventory()
        scan.conf(root, 'hypr')
        self.assertEqual(len(scan.entries), 1)
        self.file('keys/b.conf', 'bind=CTRL,space,exec,b\n')
        refreshed = M.Inventory()
        refreshed.conf(root, 'hypr')
        self.assertEqual(len(refreshed.entries), 2)
        self.assertTrue(self.hypr('source=$missing/*.conf\n').unknown)

    def test_hypr_live_precise_static_attribution(self):
        scan = self.hypr('bind=Alt,space,exec,rofi -show drun\n')
        rows = M.hypr_live(scan, [self.row('exec', 'rofi -show drun')], self.dir / 'absent.lua')
        self.assertEqual(len(rows), 1)
        self.assertIn('hyprland.conf:1', M.diagnostic(rows[0]))

    def test_hypr_dynamic_lua_is_opaque_even_with_forged_description(self):
        scan = self.hypr('')
        rows = M.hypr_live(scan, [self.row()], self.dir / 'absent.lua')
        self.assertEqual(len(rows), 1)
        text = M.diagnostic(rows[0])
        self.assertIn('a Lua function (source unavailable — live Hyprland binding)', text)
        self.assertNotIn('123', json.dumps(rows))

    def test_hypr_generated_hyprlang_exact_multiset_and_submap(self):
        self.file('atmosphera-input.conf', 'bindld=ALT,space,Input method: Japanese,exec,atmosphera ipc inputmethod toggleIM mozc\n')
        scan = self.hypr('source=./atmosphera-input.conf\n')
        own = self.row('exec', 'atmosphera ipc inputmethod toggleIM mozc')
        self.assertEqual(M.hypr_live(scan, [own], self.dir / 'absent.lua'), [])
        self.assertEqual(len(M.hypr_live(scan, [own, own], self.dir / 'absent.lua')), 1)
        self.assertEqual(len(M.hypr_live(scan, [dict(own, submap='resize')], self.dir / 'absent.lua')), 1)
        self.assertEqual(len(M.hypr_live(scan, [self.row('exec', 'different')], self.dir / 'absent.lua')), 1)

    def test_hypr_generated_lua_counts_and_surplus(self):
        lua = self.file('atmosphera-input.lua', 'hl.bind("ALT + Space", hl.dsp.exec_cmd("own"), {description="Input method: Japanese"})\n')
        scan = self.hypr('')
        self.assertEqual(M.hypr_live(scan, [self.row()], lua), [])
        surplus = M.hypr_live(scan, [self.row(), self.row(arg='999')], lua)
        self.assertEqual(len(surplus), 1)
        self.assertIn('a Lua function', M.diagnostic(surplus[0]))
        self.assertNotIn('999', json.dumps(surplus))
        self.assertEqual(len(M.hypr_live(scan, [self.row(submap='resize')], lua)), 1)

    def test_hypr_typed_lua_dispatcher_counts_only_matching_generated_rows(self):
        title = 'Input method: Japanese (mozc)'
        lua = self.file('atmosphera-input.lua',
                        'hl.bind("ALT + Space", hl.dsp.exec_cmd("atmosphera ipc inputmethod toggleIM mozc"), '
                        '{ locked = true, repeating = false, description = "' + title + '" })\n')
        scan = self.hypr('')
        own = dict(self.row('HL.Dispatcher(exec_cmd)', '6'), description=title, locked=True, repeat=False)
        external = [dict(own, dispatcher='HL.Dispatcher(exit)', arg='7'),
                    dict(own, dispatcher='function: 0xfeed', arg='8'),
                    dict(own, description='Another command', arg='9'),
                    dict(own, locked=False, arg='10'),
                    dict(own, repeat=True, arg='11'),
                    dict(own, submap='resize', arg='12')]
        self.assertEqual(M.hypr_live(scan, [own], lua), [])
        for row in external:
            with self.subTest(row=row):
                self.assertEqual(len(M.hypr_live(scan, [row], lua)), 1)
        # Older releases can report our typed declaration as __lua. A newer
        # release showing both rows must only consume the matching typed one.
        legacy = self.row('__lua', '88')
        self.assertEqual(M.hypr_live(scan, [legacy], lua), [])
        for rows in ([legacy, own], [own, legacy]):
            with self.subTest(rows=rows):
                self.assertEqual([e['action'] for e in M.hypr_live(scan, rows, lua)], ['a Lua function'])
        surplus = M.hypr_live(scan, external + [own, dict(own, arg='999')], lua)
        self.assertEqual(len(surplus), len(external) + 1)
        self.assertIn('a Lua function', M.diagnostic(surplus[1]))
        for opaque in ('999', '0xfeed'):
            self.assertNotIn(opaque, json.dumps(surplus))
        self.assertEqual(len(M.hypr_live(scan, [own], self.dir / 'absent.lua')), 1)

    def test_hypr_typed_lua_description_with_literal_tab(self):
        title = 'Input method: Japanese\t(mozc)'
        lua = self.file('atmosphera-input.lua',
                        'hl.bind("ALT + Space", hl.dsp.exec_cmd("own"), '
                        '{ locked = true, repeating = false, description = "' + title + '" })\n')
        own = dict(self.row('HL.Dispatcher(exec_cmd)', '6'), description=title, locked=True, repeat=False)
        self.assertEqual(M.hypr_live(self.hypr(''), [own], lua), [])

    def test_hypr_typed_lua_keeps_unicode_separators_in_generated_labels(self):
        label = 'Input method: Name\u2028Line\u2029Paragraph'
        lua = self.file('atmosphera-input.lua',
                        'hl.bind("ALT + Space", hl.dsp.exec_cmd("own"), '
                        '{ locked = true, repeating = false, description = "' + label + '" })\n')
        own = dict(self.row('HL.Dispatcher(exec_cmd)', '6'), description=label, locked=True, repeat=False)
        external = dict(own, description='other')
        result = M.hypr_live(self.hypr(''), [own, external], lua)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['action'], 'HL.Dispatcher(exec_cmd)')
        self.assertEqual(M.hypr_live(self.hypr(''), [own], lua), [])
        self.assertEqual(len(M.hypr_live(self.hypr(''), [external], lua)), 1)

    def test_stopped_lua_is_unknown_never_executed(self):
        root = self.file('hyprland.lua', 'error("must never execute config")\n')
        def fake(argv):
            return SimpleNamespace(returncode=0, stdout=f'lua\n{root}\n{self.dir}\n', stderr='') if argv[0] == 'bash' else SimpleNamespace(returncode=1, stdout='', stderr='stopped')
        with patch.object(M, 'command', side_effect=fake):
            result = M.inventory('hypr', self.dir)
        self.assertIn('Lua coverage unknown', result['unknown'])
        self.assertEqual(result['owners'], {})


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    assert os.getuid() != 0 and Path.home() == Path('/home/tester'), 'run in the assigned guest as tester'
    assert Path(os.environ['TMPDIR']).resolve().is_relative_to(Path('/home/tester/Projects'))
    OUT = a.output.resolve()
    assert not OUT.exists(), OUT
    OUT.mkdir()
    (OUT / 'fixtures').mkdir()
    spec = importlib.util.spec_from_file_location('effective_binds', a.source.resolve() / 'Scripts/python/src/inputmethod/effective-binds.py')
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contract))
    (OUT / 'tests.log').write_text(stream.getvalue())
    receipt = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors), passed=result.wasSuccessful())
    (OUT / 'result.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(stream.getvalue(), end='')
    print(json.dumps(receipt))
    raise SystemExit(0 if result.wasSuccessful() else 1)
