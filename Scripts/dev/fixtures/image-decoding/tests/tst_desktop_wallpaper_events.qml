import QtQuick
import QtTest
import "../desktop-wallpaper-events.js" as Events

TestCase {
  name: "DesktopWallpaperEvents"

  function test_acknowledgmentBelongsToRequest() {
    const completions = [
            {
              path: "same.png"
            },
            {
              path: "stale.png"
            }
          ];
    compare(Events.acknowledgment(completions, 1, "same.png"), null);
    const expected = {
      path: "same.png",
      cached: "cached.png"
    };
    completions.push(expected);
    compare(Events.acknowledgment(completions, 1, "same.png"), expected);
  }

  function test_overviewWaitsForAcknowledgedPicture() {
    const ack = {
      path: "new.png",
      cached: "new-cache.png"
    };
    verify(!Events.overviewReady(ack, "old.png", ack.cached, ack.cached, true));
    verify(!Events.overviewReady(ack, ack.path, "old-cache.png", ack.cached, true));
    verify(!Events.overviewReady(ack, ack.path, ack.cached, "old-cache.png", true));
    verify(!Events.overviewReady(ack, ack.path, ack.cached, ack.cached, false));
    verify(Events.overviewReady(ack, ack.path, ack.cached, ack.cached, true));
    verify(Events.overviewReady({
                                  path: "solid:#123456",
                                  cached: ""
                                }, "solid:#123456", "", "", false));
  }

  function test_failureWaitsForTerminalCandidateAndRetainsPriorPicture() {
    verify(!Events.failed("", false, null));
    verify(!Events.failed("corrupt", true, null));
    verify(!Events.failed("corrupt", false, {
                            path: "corrupt.png"
                          }));
    verify(Events.failed("corrupt", false, null));
  }

  function test_orderRejectsStaleDuplicateAndMissingCompletions() {
    const expected = ["motion", "motion", "one", "two", "solid"];
    verify(Events.inOrder(expected.map(path => ({
      path
    })), expected));
    for (const paths of [["motion", "motion", "two", "one", "solid"], ["motion", "motion", "one", "two"], ["motion", "motion", "one", "two", "solid", "solid"], ["motion", "stale", "motion", "one", "two", "solid"]]) {
      verify(!Events.inOrder(paths.map(path => ({
        path
      })), expected));
    }
  }
}
