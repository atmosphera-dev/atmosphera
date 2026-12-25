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

  function testSameContent() {
    const row = {
      summary: "Copying",
      body: "1 of 2",
      appName: "Files",
      urgency: 1,
      iconName: "folder",
      originalImage: "",
      actionsJson: "[]"
    };
    const changed = fields => Intents.sameContent(row, Object.assign({}, row, fields));
    equal([changed({}), changed({
                                  progress: 0.5,
                                  cachedImage: "/a.png",
                                  imageState: "ready"
                                })], [true, true], "display state does not make a newer notification");
    equal([
            {
              summary: "Copied"
            },
            {
              body: "2 of 2"
            },
            {
              appName: "Other"
            },
            {
              urgency: 2
            },
            {
              iconName: "check"
            },
            {
              originalImage: "/b.png"
            },
            {
              actionsJson: "[1]"
            }
          ].map(changed), [false, false, false, false, false, false, false], "each field the sender changes does");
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
    equal([letters(Rules.distinct(rules("abab"))), letters(Rules.parseRules(Rules.serialize(rules("aab"))))], ["ab", "ab"], "identical rules are one, where the first stands");
    equal([rules("ab"), rules("ba"), rules("b"), []].map(list => Rules.indexOf(list, rules("a")[0])), [0, 1, -1, -1], "a rule is found where it is now, or not at all");
    equal(Rules.indexOf(rules("a"), null), -1, "a new rule has no place yet");
    equal([Rules.parseRules(" \n"), Rules.parseRules("")], [null, null], "a blank file holds no readable rules");
    equal(Rules.parseRules(Rules.serialize(rules("ab"))), rules("ab"), "saved rules read back");
  }

    function testRuleEdits() {
    const rule = letter => rules(letter)[0] ?? null;
    // "ax" turns a into x, " x" adds x and "a " removes a.
    const edit = text => ({
    from: rule(text[0].trim()),
    to: rule(text[1].trim())
  });
    const saved = (file, ...edits) => letters(Rules.applyEdits(rules(file), edits.map(edit)));
    equal([saved("ab", "ax"), saved("ba", "ax"), saved("cab", "ax")], ["xb", "bx", "cxb"], "a change follows its rule");
    equal([saved("b", "ax"), saved("bx", "ax")], ["bx", "bx"], "a change of a missing rule adds the new one once");
    equal([saved("ab", "ab"), saved("bca", "ab"), saved("ab", "aa")], ["b", "bc", "ab"], "a change into a rule that is there leaves one");
    equal([saved("ab", "a "), saved("ba", "a "), saved("b", "a ")], ["b", "b", "b"], "a removal takes its own rule or nothing");
    equal([saved("ab", " x"), saved("ax", " x")], ["abx", "ax"], "a new rule goes to the end, once");
    equal(["ax", "ab", "a ", " x", " a"].map(text => saved("abc", text) === saved("abc", text, text)), [true, true, true, true, true], "an edit applied twice is applied once");
    equal([saved("ab", "ax", "xy"), saved("b", "ax", "xy"), saved("yb", "ax", "xy")], ["yb", "by", "yb"], "successive changes leave the last one");
    equal([saved("ab", "ab", "bc"), saved("b", "ax", "x ")], ["c", "b"], "successive edits leave no rule the user did not see");
    const known = {
    pattern: "a",
    note: "mine"
  };
    equal(Rules.editOf([known], known, {
    pattern: "b"
  }), {
    from: known,
    to: {
    pattern: "b",
    note: "mine"
  }
  }, "fields the page does not know stay");
    equal(Rules.editOf(rules("b"), rule("a"), null), null, "removing a missing rule is no edit");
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
    testSameContent();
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
