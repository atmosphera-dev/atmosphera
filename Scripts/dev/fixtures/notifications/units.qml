import QtQuick
import Quickshell
import "../../../../Helpers/NotificationActions.js" as Actions
import "../../../../Helpers/NotificationDates.js" as Dates
import "../../../../Helpers/NotificationIntents.js" as Intents
import "../../../../Helpers/NotificationRules.js" as Rules
import "../../../../Helpers/ViewportGeometry.js" as Viewport

ShellRoot {
  function equal(actual, expected, name) {
    if (JSON.stringify(actual) !== JSON.stringify(expected))
      throw new Error(`${name}: ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`);
    console.info("NOTIFICATION_CASE|" + name);
  }

  function testCurrentAction() {
    const open = {
      identifier: "open"
    };
    equal(Actions.currentAction({
                                  actions: [
                                    {
                                      identifier: "default"
                                    },
                                    open]
                                }, "open") === open, true, "the producer's own action object");
    equal(Actions.currentAction({
                                  actions: [open]
                                }, "stop"), null, "an action it does not offer");
    equal([Actions.currentAction({
                                   actions: []
                                 }, "open"), Actions.currentAction({}, "open"), Actions.currentAction(null, "open")], [null, null, null], "no actions or no producer");
  }

  function testUnread() {
    equal([Intents.isUnread(1001, 1000), Intents.isUnread(new Date(1001), 1000)], [true, true], "a later instant in the same second is unread");
    equal([Intents.isUnread(1000, 1000), Intents.isUnread(999, 1000)], [false, false], "an equal or earlier instant is seen");
    equal([Intents.isUnread(1, undefined), Intents.isUnread(new Date(NaN), 0), Intents.isUnread(undefined, 0)], [true, false, false], "a missing mark or instant");
  }

  function testRules() {
    const good = {
      pattern: "mail",
      action: "hide"
    };
    equal(Rules.usableRules([good,
                             {
                               pattern: "  "
                             },
                             {},
                             null,
                             {
                               pattern: 7
                             }
                            ]), [good], "only rules with a pattern are usable");
    equal(Rules.parseRules(JSON.stringify({
                                            rules: [good, null]
                                          })), [good], "a rules file");
    equal([Rules.parseRules("{}"), Rules.parseRules("null")], [[], []], "a file without rules");
    equal([Rules.parseRules(""), Rules.parseRules("{\"rules\": [")], [null, null], "an unfinished file");
  }

  // Letters stand for rules with that pattern.
  function rules(letters) {
    return Array.from(letters).map(letter => ({
      pattern: letter
    }));
  }

    function letters(list) {
    return list.map(rule => rule.pattern).join("");
  }

    function testRuleIdentity() {
    equal(Rules.ruleKey({
    pattern: "a",
    action: "hide"
  }) === Rules.ruleKey({
    action: "hide",
    pattern: "a"
  }), true, "field order does not make another rule");
    equal(Rules.rows(rules("aba")).map(row => row.occurrence), [0, 0, 1], "equal rules are counted");
    const second = Rules.identify(rules("aba"), 2);
    equal([rules("aba"), rules("baa"), rules("ab"), []].map(list => Rules.indexOf(list, second)), [2, 2, -1, -1], "a rule is found where it is now, or not at all");
    equal(Rules.indexOf(rules("a"), null), -1, "a new rule has no place yet");
    equal(Rules.parseRules(Rules.serialize(rules("ab"))), rules("ab"), "saved rules read back");
  }

    function testRuleEdits() {
    const row = (list, index) => Rules.identify(rules(list), index);
    const change = (list, target, pattern) => Rules.editOf(rules(list), target, pattern && {
    pattern: pattern
  });
    const saved = (file, ...edits) => letters(Rules.applyEdits(rules(file), edits));
    const edit = change("ab", row("ab", 0), "x");
    equal([saved("ab", edit), saved("ba", edit), saved("cab", edit)], ["xb", "bx", "cxb"], "a change follows its rule");
    equal([saved("b", edit), saved("bx", edit)], ["bx", "bx"], "a change of a missing rule is added once");
    const removal = change("ab", row("ab", 0), null);
    equal([saved("ab", removal), saved("ba", removal), saved("b", removal)], ["b", "b", "b"], "a removal takes its own rule or nothing");
    equal(change("b", row("ab", 0), null), null, "removing a missing rule is no edit");
    equal(saved("b", change("b", row("ab", 0), "x")), "bx", "changing a missing rule adds it");
    equal([saved("ab", change("ab", null, "x")), saved("cd", change("ab", null, "x"))], ["abx", "cdx"], "a new rule goes to the end");
    equal(saved("aa", change("aa", row("aa", 1), "x")), "ax", "the second of two equal rules is changed");
    const again = change("xb", row("xb", 0), "y");
    equal([saved("ab", edit, again), saved("b", edit, again)], ["yb", "by"], "only the last of successive changes counts");
    const added = change("a", null, "x");
    equal(saved("ax", added, change("ax", row("ax", 1), null)), "ax", "adding and removing a rule leaves an equal one in the file");
    equal(Rules.editOf([
    {
    pattern: "a",
    note: "mine"
  }
    ], Rules.identify([
    {
    pattern: "a",
    note: "mine"
  }
    ], 0), {
    pattern: "b"
  }).to, {
    pattern: "b",
    note: "mine"
  }, "fields the page does not know stay");
  }

    function testAvailableArea() {
    equal([Viewport.availableExtent(1000, 40, 10, false), Viewport.availableExtent(1000, 40, 10, true)], [950, 920], "room at an edge and in the center");
    equal([Viewport.availableExtent(undefined, 40, 10, false) === Infinity, Viewport.availableExtent(0, 0, 0, true) === Infinity], [true, true], "an unknown output limits nothing");
    equal(Viewport.availableExtent(30, 40, 10, false), 1, "no room still leaves a valid size");
    equal([Viewport.fitScale(320, 72, 320, Infinity), Viewport.fitScale(320, 72, 160, 720), Viewport.fitScale(80, 280, 800, 140)], [1, 0.5, 0.5], "only an oversized surface shrinks, by its worst axis");
  }

    // The runner sets TZ=America/New_York.
    function testDates() {
    const range = (stamp, today) => Dates.rangeFor(stamp, Dates.dayContext(Dates.dayKey(today)));
    equal(new Date(2026, 2, 9) - new Date(2026, 2, 8), 23 * 3600000, "the zone changes its clocks");
    equal([range(new Date(2026, 2, 8, 0, 30), new Date(2026, 2, 9, 0, 1)), range(new Date(2026, 2, 7, 23, 59), new Date(2026, 2, 9, 0, 1))], [1, 2], "yesterday was 23 hours long");
    equal([range(new Date(2026, 10, 1, 0, 30), new Date(2026, 10, 2, 23, 59)), range(new Date(2026, 9, 31, 23, 59), new Date(2026, 10, 2, 0, 1))], [1, 2], "yesterday was 25 hours long");
    equal([Dates.previousDayKey("2027-1-1"), Dates.previousDayKey("2028-3-1"), Dates.previousDayKey("2027-3-1")], ["2026-12-31", "2028-2-29", "2027-2-28"], "year, leap and month boundaries");
    const today = new Date(2026, 5, 15, 12);
    equal([range(today.getTime(), today), range(new Date(2026, 5, 16), today), range(NaN, today)], [0, 2, 2], "today, a future day and an invalid instant");
  }

    // Nothing listens for an exit until the configuration has loaded.
    function finish(status) {
    Qt.callLater(() => Qt.exit(status));
  }

    Component.onCompleted: {
    try {
    testCurrentAction();
    testUnread();
    testDates();
    testRules();
    testRuleIdentity();
    testRuleEdits();
    testAvailableArea();
    console.info("NOTIFICATION_PASS");
    finish(0);
  } catch (error) {
    console.error("NOTIFICATION_FAIL|" + error);
    finish(1);
  }
  }
  }
