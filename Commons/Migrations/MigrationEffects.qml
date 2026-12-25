import QtQuick
import Quickshell
import "../../Helpers/MigrationEffects.js" as Effects
import "../../Helpers" as Helpers

Scope {
  id: root

  required property string stateDir
  required property string configDir
  required property string cacheDir
  required property var report
  // The worker ends itself after 90 s, counted from when Python runs its code.
  // This longer limit is for one that never gets that far.
  property int workerLimit: 120000

  readonly property var _state: Effects.createState()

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
    const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/settings/migration_effects.py"];
    worker.run(command, finished, JSON.stringify(request));
  }

  function retire() {
    Effects.retire(_state);
    retryTimer.stop();
    worker.stop("Settings are closing");
  }

  Helpers.BoundedProcess {
    id: worker
    limit: root.workerLimit
  }

  Timer {
    id: retryTimer
    repeat: false
    onTriggered: root.pump()
  }

  Component.onDestruction: retire()
}
