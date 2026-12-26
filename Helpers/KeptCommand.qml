import QtQuick

// Keeps a shell command from the settings running for as long as it is wanted.
// A changed command replaces the running one, and an empty one runs nothing.
CommandProcess {
  id: root

  property bool wanted: false
  property string script: ""
  property string shellOption: "-c"
  // Whether becoming wanted starts the command without a wait.
  property bool startsAtOnce: false

  // Before a restart, and after a change: the command may still be being typed.
  readonly property Timer _wait: Timer {
    interval: 1000
    onTriggered: root.follow()
  }

  function follow(): void {
    if (wanted && script.trim() !== "")
      launch(["sh", shellOption, script]);
  }

  function schedule(): void {
    if (wanted && script.trim() !== "")
      _wait.restart();
    else
      _wait.stop();
  }

  onWantedChanged: {
    retire();
    schedule();
    if (startsAtOnce)
      follow();
  }
  onScriptChanged: {
    retire();
    schedule();
  }
  // Also reached when it couldn't start, which has no exited signal.
  onRunningChanged: {
    if (!running)
      schedule();
  }
}
