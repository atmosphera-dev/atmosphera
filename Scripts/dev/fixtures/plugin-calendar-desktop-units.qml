import QtQuick
import Quickshell
import "Services/Location/Calendar/CalendarMonth.js" as Month
import qs.Services.Location
import qs.Widgets

ShellRoot {
  id: root

  property int failures: 0
  readonly property QtObject firstOrigin: QtObject {}
  readonly property QtObject secondOrigin: QtObject {}
  property bool secondCurrent: true
  property var queries: []
  property var received: []
  readonly property int year: new Date().getFullYear() - 2

  readonly property QtObject provider: QtObject {
    function loadEvents(ahead, behind, complete): void {
      root.queries.push({
                          ahead,
                          behind,
                          complete
                        });
    }
  }

  function same(label, observed, expected): void {
    const passed = JSON.stringify(observed) === JSON.stringify(expected);
    if (!passed)
      ++failures;
    console.log("CALENDAR_DESKTOP_UNIT|" + JSON.stringify({
                                                            label,
                                                            observed,
                                                            expected,
                                                            passed
                                                          }));
  }

  function alwaysCurrent(): bool {
    return true;
  }

  function isSecondCurrent(): bool {
    return secondCurrent;
  }

  function receive(receipt): void {
    received.push(receipt);
  }

  function checkDesktopType(): void {
    // Resolve the same public import a plugin uses; report absence without
    // preventing the Calendar assertions from running on the baseline.
    let widget;
    try {
      widget = Qt.createQmlObject('import QtQuick; import qs.Widgets; PluginDesktopWidget { property var pluginApi: null; widgetData: ({x: 32, y: 48, scale: 1.5}); width: 50; height: 60 }', root, "publicDesktopType.qml");
    } catch (error) {
      same("public desktop wrapper resolves", String(error), "created");
      return;
    }
    same("public wrapper uses saved desktop placement and scale", [widget.x, widget.y, widget.widgetScale], [32, 48, 1.5]);
    widget.destroy();
  }

  function checkMonthRange(): void {
    const december = Month.range({
                                   year,
                                   month: 12
                                 });
    const february = Month.range({
                                   year: 2024,
                                   month: 2
                                 });
    same("December ends at local New Year", december.end, new Date(year + 1, 0, 1).valueOf());
    same("local leap month boundaries", [february.start, february.end], [new Date(2024, 1, 1).valueOf(), new Date(2024, 2, 1).valueOf()]);
    same("short years are not shifted into the twentieth century", new Date(Month.range({
                                                                                          year: 99,
                                                                                          month: 1
                                                                                        }).start).getFullYear(), 99);
    same("invalid calendar arguments", [Month.range(null), Month.range({
                                                                         year: "2024",
                                                                         month: 2
                                                                       }), Month.range({
                                                                                         year: 2.5,
                                                                                         month: 0
                                                                                       }), Month.range({
                                                                                                         year: 2024,
                                                                                                         month: 13
                                                                                                       })], [null, null, null, null]);
  }

  function checkMonthRequests(): void {
    const request = CalendarService["requestMonth"];
    same("calendar owner exposes month request", typeof request, "function");
    if (typeof request !== "function") {
      finish();
      return;
    }
    CalendarService.dataProvider = provider;
    CalendarService.available = true;
    same("invalid month does not queue", request(firstOrigin, {
                                                   year,
                                                   month: 13
                                                 }, receive, alwaysCurrent), false);
    same("stale origin cannot request", request(secondOrigin, {
                                                  year,
                                                  month: 2
                                                }, receive, isSecondCurrentAfterRetirement), false);
    same("January admitted", request(firstOrigin, {
                                       year,
                                       month: 1
                                     }, receive, alwaysCurrent), true);
    same("no inline completion", received.length, 0);
    Qt.callLater(checkFirstQuery);
  }

  function isSecondCurrentAfterRetirement(): bool {
    return false;
  }

  function checkFirstQuery(): void {
    same("one owner query", queries.length, 1);
    if (queries.length !== 1) {
      finish();
      return;
    }
    const request = CalendarService["requestMonth"];
    same("February supersedes January", request(firstOrigin, {
                                                  year,
                                                  month: 2
                                                }, receive, alwaysCurrent), true);
    same("second origin admitted independently", request(secondOrigin, {
                                                           year,
                                                           month: 1
                                                         }, receive, isSecondCurrent), true);
    secondCurrent = false;
    queries[0].complete(appointments(), "");
    Qt.callLater(checkFebruary);
  }

  function appointments(): var {
    const start = new Date(year, 1, 1).valueOf() / 1000;
    const end = new Date(year, 2, 1).valueOf() / 1000;
    return [
          {
            start: start - 7200,
            end: start,
            summary: "January only"
          },
          {
            start: start - 1800,
            end: start + 1800,
            summary: "Starts in January",
            internal: {
              secret: true
            }
          },
          {
            start: start + 3600,
            end: start + 7200,
            summary: "February"
          },
          {
            start: end,
            end: end + 3600,
            summary: "March only"
          }
        ];
  }

  function checkFebruary(): void {
    same("covered replacement joins the query already in flight", queries.length, 1);
    const receipt = received[0];
    same("only current February completes", [received.length, receipt?.status, receipt?.year, receipt?.month], [1, "ready", year, 2]);
    same("events overlap the half-open local month", receipt?.appointments.map(summary), ["Starts in January", "February"]);
    same("receipt, array and rows are read only", [Object.isFrozen(receipt), Object.isFrozen(receipt?.appointments), Object.isFrozen(receipt?.appointments[0])], [true, true, true]);
    same("provider-internal fields are excluded from the projection", receipt?.appointments[0].internal === undefined, true);
    same("the native snapshot is not filtered", CalendarService.events.length, 4);
    // An ordinary native refresh does not cover the plugin's far month.
    CalendarService.loadEvents();
    Qt.callLater(checkUncovered);
  }

  function summary(appointment): string {
    return appointment.summary;
  }

  function checkUncovered(): void {
    if (queries.length !== 2) {
      same("native refresh uses the same owner", queries.length, 2);
      finish();
      return;
    }
    same("uncovered request admitted while native query active", CalendarService.requestMonth(firstOrigin, {
                                                                                                year,
                                                                                                month: 1
                                                                                              }, receiveAndReenter, alwaysCurrent), true);
    queries[1].complete([], "");
    same("uncovered month waits for the next query", received.length, 1);
    Qt.callLater(checkRequery);
  }

  function checkRequery(): void {
    same("one follow-up covers the uncovered month", queries.length, 3);
    if (queries.length !== 3) {
      finish();
      return;
    }
    // Native range invalidation should not deliver the old provider result.
    const now = Date.now();
    CalendarService.setEventRange(firstOrigin, now, now + 86400000);
    queries[2].complete([], "retired query");
    same("invalidated query cannot settle the month", received.length, 1);
    Qt.callLater(checkProviderFailure);
  }

  function checkProviderFailure(): void {
    same("range change reuses the single query owner", queries.length, 4);
    if (queries.length !== 4) {
      finish();
      return;
    }
    queries[3].complete(appointments(), "fixture provider failed");
    same("provider failure has no appointments or inline replacement receipt", [received.length, received[1]?.status, received[1]?.appointments], [2, "error", []]);
    same("failure preserves the prior native snapshot", CalendarService.events, []);
    Qt.callLater(checkUnavailable);
  }

  function receiveAndReenter(receipt): void {
    receive(receipt);
    CalendarService.available = false;
    same("new request from a callback is admitted", CalendarService.requestMonth(firstOrigin, {
                                                                                   year,
                                                                                   month: 2
                                                                                 }, receive, alwaysCurrent), true);
  }

  function checkUnavailable(): void {
    same("unavailable provider completes separately without a query", [queries.length, received.length, received[2]?.status, received[2]?.appointments], [4, 3, "unavailable", []]);
    finish();
  }

  function finish(): void {
    console.log("CALENDAR_DESKTOP_UNITS_DONE|" + failures);
    Qt.exit(failures === 0 ? 0 : 1);
  }

  function run(): void {
    checkDesktopType();
    checkMonthRange();
    checkMonthRequests();
  }

  Component.onCompleted: Qt.callLater(root.run)
}
