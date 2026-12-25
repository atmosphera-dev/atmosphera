#!/usr/bin/env python3
"""RGB and Qt ARGB colors through schemes and templates; run in the assigned VM."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'Scripts/python/src/theming'))
from lib.color import Color, find_closest_color
from lib.material import SchemeContent
from lib.renderer import TemplateRenderer, parse_color, parse_color_argument
from lib.scheme import expand_predefined_scheme, normalize_scheme

from fixture_profile import without_shell_overrides

DIRECT = ('primary', 'on_primary', 'secondary', 'on_secondary', 'tertiary', 'on_tertiary', 'error', 'on_error',
          'surface', 'on_surface', 'surface_variant', 'on_surface_variant', 'shadow', 'background', 'on_background')


def with_alpha(scheme, alpha):
    """The same scheme, with every six-digit color written as #AARRGGBB."""
    return {mode: {key: f'#{alpha}{value[1:]}' if isinstance(value, str) and len(value) == 7 else value
                   for key, value in roles.items()} for mode, roles in scheme.items()}


def bundled():
    return json.loads((ROOT / 'Assets/ColorScheme/Catppuccin/Catppuccin.json').read_text())


class ColorTests(unittest.TestCase):
    def render(self, template, **colors):
        renderer = TemplateRenderer({'dark': colors})
        with contextlib.redirect_stderr(io.StringIO()):
            text = renderer.render(template)
        return text, renderer._error_count

    def test_rgb_and_argb_decode_to_the_same_channels(self):
        for text in ('#112233', '112233', '#ff112233', 'FF112233'):
            self.assertEqual(Color.from_hex(text), Color(17, 34, 51, 1.0), text)
        self.assertEqual(Color.from_hex('#80112233'), Color(17, 34, 51, 128 / 255))
        self.assertEqual(Color.from_hex('#00AABBCC'), Color(170, 187, 204, 0.0))

    def test_malformed_colors_are_refused(self):
        for text in ('', '#', '#123', '#12345', '#1122334', '#112233445', '##112233', ' #112233', '#112233 ',
                     '#112233\n', '#1122gg', '#１１２２３３', 'red', None, 0x112233):
            with self.subTest(text=text), self.assertRaises(ValueError):
                Color.from_hex(text)

    def test_encoding_keeps_alpha_only_when_there_is_some(self):
        self.assertEqual(Color(17, 34, 51).to_encoded_hex(), '#112233')
        for text in ('#80112233', '#00112233', '#fe112233'):
            self.assertEqual(Color.from_hex(text).to_encoded_hex(), text)
            self.assertEqual(Color.from_hex(text).to_hex(), '#112233')

    def test_opaque_argb_scheme_equals_its_rgb_twin(self):
        for name in ('authored', 'legacy'):
            scheme = bundled()
            if name == 'legacy':
                for mode in scheme.values():
                    mode.pop('mStandout'), mode.pop('mOnStandout')
            plain, encoded = normalize_scheme(scheme), normalize_scheme(with_alpha(scheme, 'ff'))
            for mode in ('dark', 'light'):
                expected = expand_predefined_scheme(plain[mode], mode)
                actual = expand_predefined_scheme(encoded[mode], mode)
                self.assertEqual({role: Color.from_hex(value) for role, value in actual.items()},
                                 {role: Color.from_hex(value) for role, value in expected.items()}, (name, mode))

    def test_translucent_scheme_keeps_authored_alpha_and_opaque_shades(self):
        source = with_alpha(bundled(), '80')
        before = deepcopy(source)
        plain = expand_predefined_scheme(bundled()['dark'], 'dark')
        expanded = expand_predefined_scheme(normalize_scheme(source)['dark'], 'dark')
        self.assertEqual(source, before)
        for role in DIRECT:
            self.assertEqual(expanded[role], '#80' + plain[role][1:], role)
        for role in ('primary_container', 'surface_container_high', 'outline', 'inverse_primary'):
            self.assertEqual(expanded[role], plain[role], role)

    def test_material_and_closest_color(self):
        self.assertEqual(SchemeContent.from_hex('#ff336699').get_dark_scheme(), SchemeContent.from_hex('#336699').get_dark_scheme())
        self.assertEqual(find_closest_color('#ffff0000', [{'name': 'blue', 'color': '#ff0000ff'}, {'name': 'red', 'color': '#f00000'}]), 'red')

    def test_formats(self):
        text, errors = self.render('{{colors.a.dark.hex}} {{colors.a.dark.hex_stripped}} {{colors.a.dark.rgb}} '
                                   '{{colors.a.dark.red}} {{colors.a.dark.rgba | set_alpha 0.5}}', a='#ff112233')
        self.assertEqual((text, errors), ('#112233 112233 rgb(17, 34, 51) 17 rgba(17, 34, 51, 0.5)', 0))
        self.assertEqual(self.render('{{colors.a.dark.rgba}}', a='#ff112233')[0], 'rgba(17, 34, 51, 1.0)')
        self.assertEqual(self.render('{{colors.a.dark.alpha}}', a='#00112233')[0], '0.0')

    def test_filters_keep_alpha(self):
        for filters in ('set_alpha 0.5 | invert', 'invert | set_alpha 0.5', 'set_alpha: 0.5 | invert | to_color'):
            self.assertEqual(self.render('{{colors.a.dark.rgba | %s}}' % filters, a='#112233'), ('rgba(238, 221, 204, 0.5)', 0))
        for filters in ('blend: "#ff0000", 0.5', "blend: '#80ff0000', 0.5", 'harmonize: #ffff0000'):
            text, errors = self.render('{{colors.a.dark.alpha | set_alpha 0.5 | %s}}' % filters, a='#112233')
            self.assertEqual((text, errors), ('0.5', 0), filters)

    def test_loop_values(self):
        loop = '<* for name, value in colors *>{{ value.dark %s }}<* endfor *>'
        self.assertEqual(self.render(loop % '| invert', a='#112233'), ('#eeddcc', 0))
        self.assertEqual(self.render(loop % '| invert', a='#80112233'), ('#80eeddcc', 0))
        self.assertEqual(self.render(loop.replace('dark %s', 'dark.rgb'), a='#80112233'), ('rgb(17, 34, 51)', 0))

    def test_color_arguments_are_read_whole(self):
        self.assertEqual(parse_color_argument('"#80112233", 0.5'), (Color(17, 34, 51, 128 / 255), '0.5'))
        self.assertEqual(parse_color_argument("'#112233'"), (Color(17, 34, 51), None))
        self.assertEqual(parse_color_argument('#112233 , 1'), (Color(17, 34, 51), '1'))
        for argument in ('"#112233', '#112233"', '"#112233\'', '#1122334', '#112233 0.5', '#112233,', '112233', 'red', ''):
            self.assertIsNone(parse_color_argument(argument), argument)
        for filters in ('harmonize: #1122334', 'harmonize: #112233, 1', 'blend: #112233', 'blend: #112233, x'):
            self.assertEqual(self.render('{{colors.a.dark.hex | %s}}' % filters, a='#445566')[1], 1, filters)

    def test_malformed_template_colors_are_errors(self):
        for value in ('#1122334', '#11223g', 'ff112233'):
            self.assertIsNone(parse_color(value))
            self.assertEqual(self.render('{{colors.a.dark.hex}}', a=value)[1], 1)

    def test_custom_colors(self):
        tokens = {}
        for text in ('#336699', '#ff336699', '#80336699'):
            renderer = TemplateRenderer({'dark': {'primary': '#aa3300'}})
            renderer._apply_custom_colors({'brand': text})
            tokens[text] = renderer.theme_data['dark']
        self.assertEqual(tokens['#336699'], tokens['#ff336699'])
        self.assertEqual(tokens['#80336699']['brand_source'], '#80336699')
        self.assertEqual(tokens['#80336699']['brand'], tokens['#336699']['brand'])

    def test_cli_matches_qt(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            scheme = with_alpha(bundled(), '80')
            (folder / 'scheme.json').write_text(json.dumps(scheme))
            (folder / 'in').write_text('{{colors.primary.dark.red}} {{colors.primary.dark.green}} '
                                       '{{colors.primary.dark.blue}} {{colors.primary.dark.alpha}}')
            subprocess.run(['timeout', '15', sys.executable, '-B', str(ROOT / 'Scripts/python/src/theming/template-processor.py'),
                            '--scheme', str(folder / 'scheme.json'), '--render', f'{folder / "in"}:{folder / "out"}'],
                           check=True, capture_output=True, timeout=20)
            (folder / 'shell.qml').write_text('import QtQuick\nimport Quickshell\nShellRoot {\n'
                                              f'  property color value: "{scheme["dark"]["mPrimary"]}"\n'
                                              '  Component.onCompleted: { console.log("QT_COLOR|" + [value.r * 255, '
                                              'value.g * 255, value.b * 255, value.a].join(" ")); Qt.callLater(Qt.quit); }\n}\n')
            log = subprocess.run(['timeout', '15', 'qs', '--no-color', '-p', str(folder / 'shell.qml')], capture_output=True, text=True,
                                 env=dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen'), timeout=20)
            qt = (log.stdout + log.stderr).split('QT_COLOR|', 1)[1].splitlines()[0]
            for have, want in zip((folder / 'out').read_text().split(), qt.split(), strict=True):
                self.assertAlmostEqual(float(have), float(want), places=2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
