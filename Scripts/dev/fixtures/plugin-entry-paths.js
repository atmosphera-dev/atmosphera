.pragma library

// What manifest entry points mean: [entry, file name, URL suffix], or [entry]
// when it is refused. plugin-entry-path-regression.py reads the array as JSON
// and runs it through the install store's rule and through the shell's.
const EXAMPLES =
[
  ["Main.qml", "Main.qml", ""],
  ["parts/Main.qml", "parts/Main.qml", ""],
  ["./Main.qml", "./Main.qml", ""],
  ["a..b.qml", "a..b.qml", ""],
  [".", ".", ""],
  ["Settings.qml?v=2", "Settings.qml", "?v=2"],
  ["Main.qml#top", "Main.qml", "#top"],
  ["Main.qml?a=1#top?b", "Main.qml", "?a=1#top?b"],
  ["Main.qml#top?b", "Main.qml", "#top?b"],
  ["Main.qml?", "Main.qml", "?"],
  ["Main.qml#", "Main.qml", "#"],
  ["Main.qml?from=../x", "Main.qml", "?from=../x"],
  [" My plugin's \"main\".qml ", " My plugin's \"main\".qml ", ""],
  ["Main%20.qml", "Main%20.qml", ""],
  ["100%.qml", "100%.qml", ""],
  ["back\\slash.qml", "back\\slash.qml", ""],
  ["$(touch x) `y`; ${z}.qml", "$(touch x) `y`; ${z}.qml", ""],
  ["\u00dcbersicht \u6f22\u5b57 \ud83c\udfb5.qml", "\u00dcbersicht \u6f22\u5b57 \ud83c\udfb5.qml", ""],
  ["1:2.qml", "1:2.qml", ""],
  [""],
  [" "],
  ["?v=2"],
  ["#top"],
  ["/etc/passwd"],
  ["//host/Main.qml"],
  [".."],
  ["../Main.qml"],
  ["parts/../Main.qml"],
  ["parts/.."],
  ["file:///etc/passwd"],
  ["https://host/Main.qml"],
  ["data:text/plain,x"],
  ["Main\u0000.qml"],
  ["Main\n.qml"],
  ["Main\u007f.qml"],
  [null],
  [true],
  [7],
  [["Main.qml"]],
  [{}]
];
