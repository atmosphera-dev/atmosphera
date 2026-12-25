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
      testAvailableArea();
      console.info("NOTIFICATION_PASS");
      finish(0);
    } catch (error) {
      console.error("NOTIFICATION_FAIL|" + error);
      finish(1);
    }
  }
}
