#!/usr/bin/env python3
"""shaders-compile.sh reports the shaders it really replaced. Guest only.

A stand-in compiler proves the bookkeeping; the last case runs the real qsb.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
REAL = [path for path in (Path('/usr/lib/qt6/bin/qsb'), Path('/usr/lib64/qt6/bin/qsb')) if path.exists()]
# Called as: qsb --qt6 -o OUTPUT SOURCE. The source's text says what to do.
COMPILER = '''#!/bin/bash
echo "$4" >> "$(dirname "$0")/calls"
case "$(cat "$4")" in
  invalid) echo "syntax error in $4" >&2; exit 1 ;;
  silent) exit 0 ;;
  empty) : > "$3" ;;
  terminate) echo partial > "$3"; kill -TERM "$PPID" ;;
  *) { printf 'compiled '; cat "$4"; } > "$3" ;;
esac
'''


class ShadersCompileTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='shaders-compile-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "a 'quoted' tree"
        for name in ('Scripts/dev', 'Shaders/frag', 'Shaders/qsb'):
            (self.root / name).mkdir(parents=True)
        shutil.copy(ROOT / 'Scripts/dev/shaders-compile.sh', self.root / 'Scripts/dev')
        self.compiler = self.base / 'qsb'
        self.compiler.write_text(COMPILER)
        self.compiler.chmod(0o755)
        self.output = self.root / 'Shaders/qsb'

    def sources(self, **texts):
        for name, text in texts.items():
            (self.root / f'Shaders/frag/{name}.frag').write_text(text)
            (self.output / f'{name}.frag.qsb').write_text('old')

    def compile(self, *names, compiler=None):
        """Run from the tree's root, where the older script needs to be."""
        return subprocess.run(['bash', 'Scripts/dev/shaders-compile.sh', *names], cwd=self.root, capture_output=True,
                              text=True, timeout=60, env={'PATH': '/usr/bin:/bin', 'QSB_BIN': str(compiler or self.compiler)})

    def outputs(self):
        return {path.name.removesuffix('.frag.qsb'): path.read_text() for path in self.output.iterdir()}

    def calls(self):
        log = self.base / 'calls'
        return [Path(line).name for line in log.read_text().splitlines()] if log.exists() else []

    def assert_refused(self, result, unchanged):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn('complete', result.stdout)
        self.assertNotIn('Compiled', result.stdout)
        self.assertEqual(self.outputs(), dict.fromkeys(unchanged, 'old'))

    def test_all_and_named_shaders(self):
        self.sources(b='two', a='one')
        (self.root / 'Shaders/frag/shared.glsl').write_text('include')
        result = self.compile('b.frag', 'b.frag')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['b.frag'])
        self.assertEqual(self.outputs(), {'a': 'old', 'b': 'compiled two'})
        result = self.compile()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['b.frag', 'a.frag', 'b.frag'])
        self.assertEqual(self.outputs(), {'a': 'compiled one', 'b': 'compiled two'})
        self.assertIn('complete: 2 shader(s)', result.stdout)

    def test_hidden_shaders_are_part_of_all(self):
        self.sources(a='one', **{'.hidden': 'two'})
        result = self.compile()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.outputs(), {'a': 'compiled one', '.hidden': 'compiled two'})

    def test_a_failed_compile_replaces_nothing(self):
        for failure in ('invalid', 'silent', 'empty'):
            for texts in (dict(a=failure, b='two'), dict(a='one', b=failure)):
                with self.subTest(texts=texts):
                    self.sources(**texts)
                    result = self.compile()
                    self.assert_refused(result, 'ab')
                    self.assertIn(f'{"a" if texts["a"] == failure else "b"}.frag', result.stderr)
                    self.assertIn('1 of 2', result.stderr)

    def test_a_request_that_cannot_be_met_compiles_nothing(self):
        self.sources(a='one')
        (self.root / 'Shaders/frag/shared.glsl').write_text('include')
        for name in ('missing.frag', 'shared.glsl', '../frag/a.frag', ''):
            for names in (('a.frag', name), (name, 'a.frag')):
                with self.subTest(names=names):
                    self.assert_refused(self.compile(*names), 'a')
        self.assertEqual(self.calls(), [])

    def test_no_sources_or_compiler(self):
        self.assert_refused(self.compile(), '')
        self.sources(a='one')
        self.assert_refused(self.compile(compiler=self.base / 'absent'), 'a')

    def test_a_failed_replacement_names_what_was_replaced(self):
        self.sources(a='one', b='two', c='three')
        (self.output / 'b.frag.qsb').unlink()
        (self.output / 'b.frag.qsb').mkdir()
        result = self.compile()
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('complete', result.stdout)
        self.assertIn('Compiled a.frag', result.stdout)
        self.assertNotIn('Compiled b.frag', result.stdout)
        self.assertIn('1 of 3', result.stderr)
        self.assertEqual((self.output / 'c.frag.qsb').read_text(), 'old')
        self.assertEqual(len(list(self.output.iterdir())), 3)

    def test_termination_leaves_no_partial_output(self):
        self.sources(a='one', b='terminate')
        result = self.compile()
        self.assert_refused(result, 'ab')
        self.assertEqual(result.returncode, 143)

    @unittest.skipUnless(REAL, 'qsb is not installed')
    def test_real_compiler(self):
        source = ('#version 440\nlayout(location = 0) out vec4 fragColor;\n'
                  'layout(std140, binding = 0) uniform buf { mat4 qt_Matrix; float qt_Opacity; };\n'
                  'void main() { fragColor = vec4(qt_Opacity); }\n')
        self.sources(good=source, bad=source.replace('qt_Opacity)', 'missing)'))
        self.assert_refused(self.compile(compiler=REAL[0]), ('good', 'bad'))
        result = self.compile('good.frag', compiler=REAL[0])
        self.assertEqual(result.returncode, 0, result.stderr)
        dump = subprocess.run([str(REAL[0]), '--dump', str(self.output / 'good.frag.qsb')],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(dump.returncode, 0, dump.stderr)
        self.assertIn('Fragment', dump.stdout)


if __name__ == '__main__':
    unittest.main()
