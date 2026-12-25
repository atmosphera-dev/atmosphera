#!/usr/bin/env python3
"""Guest-only: a malformed custom emoji row must not break or hide valid emojis."""
import json

from qml_tree import TreeTest, main

UNITS = r'''
  Component.onCompleted: {
    const good = {emoji: "a", name: "", keywords: [], category: "", extra: 1};
    const bad = [null, 7, "x", [], {}, {emoji: ""}, {emoji: 1, name: "", keywords: [], category: ""},
                 {emoji: "a", keywords: [], category: ""}, {emoji: "a", name: "", keywords: []},
                 {emoji: "a", name: "", keywords: "k", category: ""}, {emoji: "a", name: "", keywords: ["k", 1], category: ""}];
    const mixed = EmojiData.admitCorpus(bad.concat([good]));
    check("only the valid row is admitted", mixed.records, [good]);
    check("rejections are counted by reason", mixed.rejected,
          {"not an object": 4, "missing emoji": 3, "missing name": 1, "missing category": 1, "invalid keywords": 2});
    mixed.records[0].keywords.push("changed");
    check("admitted rows are copies", good.keywords, []);
    for (const root of [null, {}, "text", 3])
      check("not a list: " + JSON.stringify(root), EmojiData.admitCorpus(root), {records: [], rejected: {"not a list": 1}});
    check("not JSON", EmojiData.parseCorpus("{"), {records: [], rejected: {"not JSON": 1}});
    check("empty file", EmojiData.parseCorpus(""), {records: [], rejected: {}});
    const merged = EmojiData.mergeCorpora([{emoji: "1", name: "one"}, {emoji: "2", name: "two"}],
                                          [{emoji: "3", name: "three"}, {emoji: "1", name: "first"}, {emoji: "1", name: "last"}]);
    check("override keeps the position", merged.map(row => row.emoji + row.name), ["1last", "2two", "3three"]);
    check("odd category names are ordinary", EmojiData.categoryCounts([{category: "constructor"}, {category: "__proto__"}, {category: "__proto__"}, {category: ""}]),
          [{name: "constructor", count: 1}, {name: "__proto__", count: 2}, {name: "other", count: 1}]);
    check("inherited names are not usage", EmojiData.usageOf({}, "constructor"), {count: 0, lastUsed: 0});
    check("malformed usage counts as none", EmojiData.usageOf({a: {count: "9", lastUsed: null}}, "a"), {count: 0, lastUsed: 0});
    let usage = EmojiData.recordedUsage({kept: {count: 4, lastUsed: 2}}, "__proto__", 10);
    usage = EmojiData.recordedUsage(usage, "__proto__", 11);
    check("any text is a usage key", JSON.parse(JSON.stringify(usage)).kept, {count: 4, lastUsed: 2});
    check("odd key counts", EmojiData.usageOf(usage, "__proto__"), {count: 2, lastUsed: 11});
    check("odd key is stored", JSON.stringify(usage).includes('"__proto__":{"count":2'), true);
    finish();
  }
'''

CONSUMER = r'''
  EmojiProvider {
    id: provider
    launcher: QtObject { function updateResults() {} function close() {} }
  }
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!EmojiService.loaded)
        return;
      stop();
      const names = query => provider.getResults(">emoji " + query).map(row => row.name);
      check("search still works", names("alpha"), ["alpha builtin"]);
      check("an invalid override hides nothing", names("beta"), ["beta builtin"]);
      check("a valid override replaces", names("gamma"), ["gamma custom"]);
      check("literal custom text", names("shrug"), ["shrug"]);
      provider.selectedCategory = "all";
      check("browse all", names(""), ["alpha builtin", "beta builtin", "gamma custom", "shrug", "empty"]);
      provider.selectedCategory = "letters";
      check("browse a category", names(""), ["alpha builtin", "beta builtin", "gamma custom"]);
      check("category counts", EmojiService.getCategoriesWithCounts(),
            [{name: "letters", count: 3}, {name: "constructor", count: 1}, {name: "other", count: 1}]);
      EmojiService.usageCounts = {b: {count: 1, lastUsed: 5}, a: {count: 3, lastUsed: 5}, g: {count: "x", lastUsed: 9}};
      provider.selectedCategory = "recent";
      check("recent ignores malformed usage", names(""), ["alpha builtin", "beta builtin"]);
      finish();
    }
  }
'''


def row(emoji, name, category="letters", keywords=()):
    return dict(emoji=emoji, name=name, category=category, keywords=list(keywords))


class EmojiDataTest(TreeTest):
    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/EmojiData.js")
        tree.shell('import "Helpers/EmojiData.js" as EmojiData', UNITS)
        self.assertShellPasses(tree)

    def test_provider_survives_malformed_custom_rows(self):
        tree = self.tree()
        tree.product("Services/Keyboard/EmojiService.qml", "Modules/Panels/Launcher/Providers/EmojiProvider.qml",
                     "Helpers", "Scripts/python/src/keyboard")
        tree.singleton("Commons/Settings.qml", '''
          readonly property string configDir: Quickshell.env("TREE") + "/config/"
          readonly property string cacheDir: Quickshell.env("TREE") + "/cache/"
          readonly property var data: ({appLauncher: {iconMode: "tabler"}})''')
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        tree.singleton("Commons/Logger.qml", "function d() {} function i() {} function e() {}\n"
                       'function w(...words) { console.log("WARN", words.join(" ")); }')
        tree.write("Assets/Launcher/emoji.json", json.dumps(
            [row("a", "alpha builtin", keywords=["first"]), row("b", "beta builtin"), row("g", "gamma builtin")]))
        tree.write("config/emoji.json", json.dumps(
            [None, "private words", {"emoji": "x"}, {"emoji": "b", "name": "beta broken"},
             row("g", "gamma custom"), row("$(x) \"'", "shrug", "constructor"), row("e", "empty", "")]))
        tree.shell("import qs.Commons\nimport qs.Services.Keyboard\nimport qs.Modules.Panels.Launcher.Providers", CONSUMER)
        log = self.assertShellPasses(tree)
        self.assertIn("WARN EmojiService Ignored 2 user emoji entries: not an object", log)
        self.assertNotIn("private words", log)


if __name__ == "__main__":
    main()
