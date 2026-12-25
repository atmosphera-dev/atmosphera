import QtQuick
import Quickshell
import "../../../../Helpers/NotificationActions.js" as Actions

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

  // Nothing listens for an exit until the configuration has loaded.
  function finish(status) {
    Qt.callLater(() => Qt.exit(status));
  }

  Component.onCompleted: {
    try {
      testCurrentAction();
      console.info("NOTIFICATION_PASS");
      finish(0);
    } catch (error) {
      console.error("NOTIFICATION_FAIL|" + error);
      finish(1);
    }
  }
}
