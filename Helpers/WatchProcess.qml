import QtQuick
import Quickshell.Io

// Keeps a watching helper running for as long as it is wanted. A helper that
// ended and one that couldn't be started recover in the same way: another try
// after a growing wait. The owner calls confirmWorking() once the helper has
// shown that it watches; only that makes the next wait short again.
Process {
  id: root

  property bool wanted: false
  readonly property RetryTimer retry: RetryTimer {
    onTriggered: root.follow()
  }

  // The helper ended or couldn't be started: changes can be missed from here on.
  signal stopped

  stdinEnabled: true

  function confirmWorking(): void {
    retry.reset();
  }

  function follow(): void {
    if (wanted && !running)
      running = true;
  }

  function recover(): void {
    stopped();
    if (wanted)
      retry.schedule(8000);
  }

  onWantedChanged: {
    retry.stop();
    if (wanted)
      follow();
    else
      running = false;
  }

  // Quickshell reports a failed start only here, without exited.
  onRunningChanged: {
    if (!running)
      recover();
  }
}
