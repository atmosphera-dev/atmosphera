import QtQuick
import QtTest
import "../wallpaper-api-events.js" as Events

TestCase {
  name: "WallpaperApiEvents"

  function test_phaseWaitsForItsOwnRequests() {
    verify(!Events.phaseReady({
                                missing: [
                                  {}
                                ],
                                previous: [
                                  {}
                                ]
                              }, ["missing", "refusing"]));
    verify(Events.phaseReady({
                               missing: [
                                 {}
                               ],
                               refusing: [
                                 {}
                               ],
                               previous: [
                                 {}
                               ]
                             }, ["missing", "refusing"]));
  }

  function test_exactlyOneSettlementWithExpectedOutcome() {
    const ready = {
      ok: true,
      reason: ""
    };
    verify(Events.settlementMatches([ready], ""));
    verify(!Events.settlementMatches([ready, ready], ""));
    verify(!Events.settlementMatches(undefined, ""));
    verify(Events.settlementMatches([
                                      {
                                        ok: false,
                                        reason: "refused"
                                      }
                                    ], "refused"));
    verify(!Events.settlementMatches([ready], "refused"));
  }

  function test_notificationPrecedesItsOwnSettlement() {
    const signal = ["changed", "output", "/picture"];
    const settlement = ["settled", "accepted"];
    verify(Events.notifiedBefore([signal, settlement], "accepted", "output", "/picture"));
    verify(!Events.notifiedBefore([settlement, signal], "accepted", "output", "/picture"));
    verify(!Events.notifiedBefore([["changed", "other", "/picture"], settlement], "accepted", "output", "/picture"));
    verify(!Events.notifiedBefore([signal, ["settled", "dark"]], "accepted", "output", "/picture"));
    verify(!Events.notifiedBefore([signal, ["settled", "dark"], settlement], "accepted", "output", "/picture"));
  }

  function test_reloadsOnlyAfterExpectedSlotsAreOnDisk() {
    const expected = {
      output: {
        light: "/light",
        dark: "/dark"
      },
      disconnected: {
        light: "",
        dark: ""
      }
    };
    const contents = '{"wallpapers":{"output":{"light":"/light","dark":"/dark"},"disconnected":{"light":"","dark":""}}}';
    verify(Events.persistedSlots(contents, expected));
    verify(!Events.persistedSlots("", expected));
    verify(!Events.persistedSlots('{"wallpapers":', expected));
    verify(!Events.persistedSlots('{"wallpapers":{"output":{"light":"/light","dark":"/dark"}}}', expected));
    verify(!Events.persistedSlots('{"wallpapers":{"output":{"light":"/light","dark":"/dark"},"disconnected":{"light":""}}}', expected));
    verify(!Events.persistedSlots(contents, {
                                    output: {
                                      light: "/stale",
                                      dark: "/dark"
                                    }
                                  }));
  }
}
