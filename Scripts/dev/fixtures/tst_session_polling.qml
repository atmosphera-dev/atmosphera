import QtQuick
import QtTest
import "../../../Helpers/SessionPolling.js" as Polling

TestCase {
  name: "SessionPolling"

  function test_only_unlocked_session_polls() {
    verify(Polling.allowed(false, "unlocked"));
    verify(!Polling.allowed(true, "unlocked"));
    for (const state of ["starting", "engaged", "engaged-unconfirmed(external)", "recovering", "unlocking"])
      verify(!Polling.allowed(false, state), state);
  }
}
