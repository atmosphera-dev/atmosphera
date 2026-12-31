#!/usr/bin/env python3
"""Check that accepted shared findings cannot hide another runtime error."""

import unittest

from filechooser_known_main import known_main_errors


class KnownMainTests(unittest.TestCase):
    def message(self, path="Services/UI/ImageInput.qml", line=99, function="reset"):
        return (f"  WARN scene: @{path}[{line}:-1]: TypeError: Property '{function}'"
                " of object ImageInput_QMLTYPE_229(0x7f297c282380) is not a function")

    def test_exact_accepted_findings_stay_visible(self):
        lines = [self.message(), self.message(line=105, function="retire")]
        self.assertEqual(known_main_errors(lines), ([], lines))

    def test_other_lines_functions_paths_and_errors_still_fail(self):
        lines = [
            self.message(line=98), self.message(function="retire"),
            self.message(path="Services/Files/FileCompletion.qml", function="schedule"),
            self.message().replace("TypeError", "ReferenceError"),
            self.message().replace("is not a function", "is undefined"),
            self.message(path="Elsewhere/ImageInput.qml"),
        ]
        self.assertEqual(known_main_errors(lines), (lines, []))

    def test_mixed_errors_are_not_lost(self):
        known = self.message()
        error = self.message(function="somethingElse")
        self.assertEqual(known_main_errors([known, error]), ([error], [known]))


if __name__ == "__main__":
    unittest.main()
