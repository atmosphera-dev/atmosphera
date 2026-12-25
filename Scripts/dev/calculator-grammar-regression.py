#!/usr/bin/env python3
"""Guest-only: calculator expressions follow the usual rules of arithmetic."""
from qml_tree import TreeTest, main

GRAMMAR = r'''
  Component.onCompleted: {
    const cases = {
      // Powers group from the right and bind tighter than a sign.
      "2^3": 8, "2^3^2": 512, "2^-1": 0.5, "2^-2": 0.25, "-2^2": -4, "(-2)^2": 4, "(2+3)^2": 25, "2^(1+2)": 8, "2^-2^2": 0.0625,
      "2**3": 8, "2**3**2": 512, "2*3^2": 18, "sqrt(16)^2": 16, "2^sqrt(9)": 8, "((1+1)^(2+1))^2": 64, "-(2)^2": -4, "4^0.5": 2,
      "1+2*3": 7, "(1+2)*3": 9, "8-3-2": 3, "16/4/2": 2, "7%4": 3, "-7%4": -3, "2--3": 5, "2+-3": -1, "--2": 2, "+5-1": 4,
      ".5+0.25": 0.75, "007+1": 8, "1e3+1": 1001, "1e-3*2": 0.002, "2E+2-1": 199, " 1 + 2 ": 3,
      "pi*1": Math.PI, "e^1": Math.E, "PI-pi": 0,
      "sin(0)": 0, "cos(0)": 1, "tan(0)": 0, "asin(1)": Math.PI / 2, "acos(1)": 0, "atan(1)": Math.PI / 4, "atan2(1, 1)": Math.PI / 4,
      "sind(30)": 0.5, "cosd(60)": 0.5, "tand(45)": 1, "sinh(0)": 0, "cosh(0)": 1, "tanh(0)": 0, "asinh(0)": 0, "acosh(1)": 0, "atanh(0)": 0,
      "log(1000)": 3, "ln(e)": 1, "exp(0)": 1, "pow(2, 10)": 1024, "sqrt(9)": 3, "cbrt(27)": 3,
      "abs(-3)": 3, "floor(2.7)": 2, "ceil(2.1)": 3, "round(2.5)": 3, "trunc(-2.7)": -2, "min(3, 1, 2)": 1, "max(4)": 4,
      "max(min(5, 3), pow(2, 2))": 4, "random()*0": 0
    };
    for (const expression in cases) {
      let value = NaN;
      try {
        value = AdvancedMath.evaluate(expression);
      } catch (error) {}
      check(expression + " = " + value, Math.abs(value - cases[expression]) <= 1e-12, true);
    }
    const invalid = ["", "1+", "*2", "2^", "(1", "1)", "()", "1 2", "2 pi", "2(3)", "1,2", ".", "1.", "1.2.3", "1e", "2e+", "1..2",
                     "sin", "sin()", "sin(1,2)", "sin(1,)", "pow(2)", "pow(1,2,3)", "atan2(1)", "min()", "random(1)", "foo(1)", "constructor(1)",
                     "pi(1)", "ln2+1", "1/0", "sqrt(-1)", "10^400", "2=2", "a.b", "1;2", "2***3"];
    for (const expression of invalid) {
      let outcome = "accepted";
      try {
        AdvancedMath.evaluate(expression);
      } catch (error) {
        outcome = error.message.startsWith("Evaluation failed: ") ? "rejected" : error.message;
      }
      check("invalid: " + expression, outcome, "rejected");
    }
    finish();
  }
'''

PROVIDER = r'''
  readonly property var expressions: ["2^3^2", "2^-2", "-2^2", "(2+3)^2", "2^0.5"]
  readonly property var answers: ["512", "0.25", "-4", "25", "1.4142135624"]
  property int index: 0
  CalculatorProvider { id: provider; launcher: QtObject { property int closed: 0; function close() { closed++; } } }
  Component.onCompleted: {
    for (const query of ["(2+3", "2^", "firefox", "sin", ""])
      check("no result for " + query, provider.getResults(query), []);
    copyNext();
  }
  function copyNext() {
    const rows = provider.getResults(expressions[index]);
    check(expressions[index], rows.map(row => row.name), [answers[index]]);
    if (rows.length === 0)
      return finish();
    rows[0].onActivate(null);
    copied.running = true;
  }
  Process {
    id: copied
    command: ["sh", "-c", "while [ ! -e \"$TREE/copied\" ]; do sleep .02; done; cat \"$TREE/copied\"; rm \"$TREE/copied\""]
    stdout: StdioCollector { id: content }
    onExited: {
      check("copied " + expressions[index], content.text, answers[index]);
      if (++index < expressions.length)
        return copyNext();
      check("the launcher closed after each copy", provider.launcher.closed, expressions.length);
      finish();
    }
  }
'''


class CalculatorTest(TreeTest):
    def test_grammar(self):
        tree = self.tree()
        tree.product("Helpers/AdvancedMath.js")
        tree.shell('import "Helpers/AdvancedMath.js" as AdvancedMath', GRAMMAR)
        self.assertShellPasses(tree)

    def test_shown_and_copied_result(self):
        tree = self.tree()
        tree.product("Helpers/AdvancedMath.js", "Modules/Panels/Launcher/Providers/CalculatorProvider.qml")
        tree.singleton("Commons/Settings.qml", 'readonly property var data: ({appLauncher: {iconMode: "tabler"}})')
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        tree.singleton("Commons/Logger.qml", "function d() {}")
        tree.write("Services/Keyboard/Unused.qml", "import QtQuick\nItem {}")
        tree.program("wl-copy", 'cat > "$TREE/copied.new"; mv "$TREE/copied.new" "$TREE/copied"')
        tree.shell("import qs.Commons\nimport qs.Modules.Panels.Launcher.Providers", PROVIDER)
        self.assertShellPasses(tree)


if __name__ == "__main__":
    main()
