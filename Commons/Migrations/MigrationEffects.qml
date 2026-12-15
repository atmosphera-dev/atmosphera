import QtQuick
import Quickshell
import "../../Helpers/MigrationEffects.js" as Effects
import "../../Helpers/OwnedProcess.js" as OwnedProcess

Scope {
  id: root

  required property string stateDir
  required property string configDir
  required property string cacheDir
  required property var report

  readonly property var _state: Effects.createState()
  property var _child: null

  function accept(effects) {
    Effects.enqueue(_state, effects);
    if (!retryTimer.running)
      pump();
  }

  function pump() {
    const state = _state;
    const attempt = Effects.begin(state);
    if (!attempt)
      return;

    function finished(result) {
      const outcome = Effects.settle(state, attempt, result);
      if (!outcome)
        return;
      root._child = null;
      if (outcome.status === "retry") {
        retryTimer.interval = state.delay;
        retryTimer.start();
      } else {
        Qt.callLater(function advance() {
          if (!state.retired)
            root.pump();
        });
      }
      root.report(outcome);
    }

    const request = {
      stateDir: stateDir,
      configDir: configDir,
      cacheDir: cacheDir,
      effects: attempt
    };
    const command = ["timeout", "--kill-after=5s", "90s", "python3", "-B", Quickshell.shellDir + "/Scripts/python/src/settings/migration_effects.py"];
    const child = OwnedProcess.run(root, command, JSON.stringify(request), finished);
    // FailedToStart may settle synchronously before run() returns.
    if (state.active === attempt)
      _child = child;
  }

  function retire() {
    Effects.retire(_state);
    retryTimer.stop();
    if (_child) {
      _child.running = false;
      _child = null;
    }
  }

  Timer {
    id: retryTimer
    repeat: false
    onTriggered: root.pump()
  }

  Component.onDestruction: retire()
}
