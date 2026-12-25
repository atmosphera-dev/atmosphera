#!/usr/bin/env python3
"""Every spelling of an import reaches every lint tool that reads imports."""
import importlib.util
from pathlib import Path
import tempfile
import unittest


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


IDENTIFIERS = load('identifiers', 'qml-identifiers.py')
METADATA = load('native_metadata', 'qml-native-metadata.py')
LINT_CI = load('lint_ci', 'qml-lint-ci.py')

# How one module can be imported without an alias, and with the alias "A".
PLAIN = ['import {0}', 'import {0};', '  import {0} ;  ', 'import {0} 1', 'import {0} 1.0;', 'import {0} // why',
         'import /* why */ {0}', 'import {0} /* a\nb */', 'import\n  {0}', 'import QtQuick; import {0}',
         'pragma Singleton\nimport {0}', 'import {0}\r']
ALIASED = ['import {0} as A', 'import {0} as A;', 'import {0} 1 as A', 'import {0} 1.0 as A; // why',
           '.import {0} as A', '.import {0} 1.0 as A']
# Import text that isn't an import, and declarations Qt rejects.
NOT_IMPORTS = ['// import {0}', '/*\nimport {0}\n*/', 'QtObject {{ property string s: "import {0}" }}',
               'QtObject {{\n  property string s: `\nimport {0}\n`\n}}', 'var pattern = /import {0}/;',
               'QtObject {{\nimport {0}\n}}', 'import {0} as', 'import {0} 1.', 'import {0} 1.0.0', 'import {0} from "x"',
               'import {0} QtQuick', 'important {0}', 'item.import {0}', 'import "{0}"']


class ImportsTest(unittest.TestCase):
    def modules(self, text):
        return [(item.target, item.alias) for item in IDENTIFIERS.import_declarations(text)
                if item.kind == 'module' and item.target != 'QtQuick']

    def test_reader(self):
        for alias, spellings in ((None, PLAIN), ('A', ALIASED)):
            for spelling in spellings:
                with self.subTest(spelling=spelling):
                    text = spelling.format('Some.Module') + '\nQtObject {}\n'
                    self.assertEqual(self.modules(text), [('Some.Module', alias)])
        for text in NOT_IMPORTS:
            with self.subTest(text=text):
                self.assertEqual(self.modules(text.format('Some.Module') + '\n'), [])

    def test_paths_are_not_modules(self):
        read = IDENTIFIERS.import_declarations
        self.assertEqual(read('import "../a b"\nimport "x.js" as X; import QtQuick 2.15\nItem {}'),
                         [('path', '../a b', None), ('path', 'x.js', 'X'), ('module', 'QtQuick', None)])
        self.assertEqual(read('.pragma library\n.import "Other.js" as Other\nfunction f() { return "import No"; }'),
                         [('path', 'Other.js', 'Other')])

    def test_names_in_any_script(self):
        self.assertEqual(self.modules('import Some.Module as Q\u00c4\nimport Other_1.$x as \u0416\nItem {}'),
                         [('Some.Module', 'Q\u00c4'), ('Other_1.$x', '\u0416')])
        self.assertEqual(self.modules('import Some.Module as 1Q\nItem {}'), [])

    def test_end_of_file_and_earlier_spans(self):
        text = 'import Some.Module'
        self.assertEqual(self.modules(text), [('Some.Module', None)])
        text = '/* { */ import Some.Module\nItem {}'
        self.assertEqual(IDENTIFIERS.import_declarations(text, IDENTIFIERS.lex(text)[1]),
                         IDENTIFIERS.import_declarations(text))

    def consumer(self, project, module, aliased):
        """Whether each spelling reaches one lint tool; aliased says if an alias may hide it."""
        with tempfile.TemporaryDirectory(prefix='qml-imports-') as temporary:
            path = Path(temporary) / 'Test.qml'
            for spellings, expected in ((PLAIN, [module]), (ALIASED, [module] if aliased else []), (NOT_IMPORTS, [])):
                for spelling in spellings:
                    with self.subTest(module=module, spelling=spelling):
                        path.write_text(spelling.format(module) + '\nQtObject {}\n')
                        self.assertEqual([name for name in project(path) if name != 'QtQuick'], expected)

    def test_shadowing_reads_unaliased_modules(self):
        self.consumer(lambda path: IDENTIFIERS.file_imports(path.read_text()), 'Quickshell.Io', False)

    def test_native_metadata_reads_quickshell_modules(self):
        self.consumer(lambda path: sorted(METADATA.imported_modules([path])), 'Quickshell.Io', True)
        self.consumer(lambda path: sorted(METADATA.imported_modules([path.parent])), 'Quickshell', True)

    def test_full_tree_lint_reads_shell_modules(self):
        self.consumer(lambda path: LINT_CI.qs_imports([path]), 'qs.Services.UI', True)


if __name__ == '__main__':
    unittest.main()
