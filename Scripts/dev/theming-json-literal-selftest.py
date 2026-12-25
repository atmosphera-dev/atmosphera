#!/usr/bin/env python3
"""Values inserted by templates stay data; run in the assigned VM."""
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
from lib.renderer import TemplateRenderer, decode_literal_text

PATHS = ['/w/plain.png', '/w/a "quoted" name.png', '/w/back\\slash.png', '/w/two\\\\slashes.png', '/w/\\n.png',
         '/w/line\nbreak.png\n', '/w/tab\t.png', '/w/café 壁紙.png', '/w/{{image}} {{closest_color}} <* if x *>.png', '']


class JsonLiteralTests(unittest.TestCase):
    def render(self, template, image='', closest=''):
        renderer = TemplateRenderer({'dark': {'primary': '#112233'}}, image_path=image)
        renderer.closest_color = closest
        with contextlib.redirect_stderr(io.StringIO()):
            text = renderer.render(template)
        return text, renderer._error_count

    def test_json_filter_round_trips_every_path(self):
        for path in PATHS:
            text, errors = self.render('{"a": {{ image | json }}}', path, 'red')
            self.assertEqual((json.loads(text), errors), ({'a': path}, 0))

    def test_json_filter_order_and_arguments(self):
        self.assertEqual(self.render('{{ image | lower_case | json }}', 'A"B'), ('"a\\"b"', 0))
        self.assertEqual(self.render('{{ image | json | lower_case }}', 'A"B'), ('"a\\"b"', 0))
        self.assertEqual(self.render('{{colors.primary.dark.hex | json}}'), ('"#112233"', 0))
        self.assertEqual(self.render('{{colors.primary.dark.hex | replace: "#", "x" | json}}'), ('"x112233"', 0))
        self.assertEqual(self.render('{{ image | json: "x" }}', 'a')[1], 1)

    def test_only_authored_text_is_unescaped(self):
        self.assertEqual(decode_literal_text('a\\\\b\\n'), 'a\\b\\n')
        for template, expected in (('\\\\{{image}}\\\\', '\\x\\\\y\\'),
                                   ('<* if {{image}} *>\\\\{{image}}<* endif *>', '\\x\\\\y'),
                                   ('<* for i in 0..2 *>{{image}}\\\\<* endfor *>', 'x\\\\y\\' * 2),
                                   ('{{ image | replace: "x", "\\\\" }}', '\\\\\\y')):
            self.assertEqual(self.render(template, 'x\\\\y'), (expected, 0), template)

    def test_closest_color_is_resolved_once(self):
        self.assertEqual(self.render('{{closest_color}} {{ closest_color | json }} {{image}}', '{{closest_color}}', 'red'),
                         ('red "red" {{closest_color}}', 0))
        self.assertEqual(self.render('{{closest_color}}')[0], '{{closest_color}}')

    def test_configured_closest_color_reaches_file_and_hook(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'in').write_text('{{ closest_color }}')
            (folder / 'config.toml').write_text(
                f'[templates.t]\ninput_path = "{folder}/in"\noutput_path = "{folder}/out"\n'
                'compare_to = "{{colors.primary.dark.hex}}"\n'
                'colors_to_compare = [{name = "navy", color = "#112244"}, {name = "red", color = "#ff0000"}]\n'
                f'post_hook = "printf %s {{{{closest_color}}}} > {folder}/hook"\n')
            TemplateRenderer({'dark': {'primary': '#112233'}}).process_config_file(folder / 'config.toml')
            self.assertEqual(((folder / 'out').read_text(), (folder / 'hook').read_text()), ('navy', 'navy'))

    def test_shipped_pywalfox_template_through_the_cli(self):
        template = ROOT / 'Assets/Templates/pywalfox.json'
        scheme = ROOT / 'Assets/ColorScheme/Catppuccin/Catppuccin.json'
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'colors.json'
            for path in PATHS[:-1]:
                command = ['timeout', '15', sys.executable, '-B', str(ROOT / 'Scripts/python/src/theming/template-processor.py'),
                           path, '--scheme', str(scheme), '--render', f'{template}:{output}']
                subprocess.run(command, check=True, capture_output=True, timeout=20)
                self.assertEqual(json.loads(output.read_text())['wallpaper'], path)


if __name__ == '__main__':
    unittest.main(verbosity=2)
