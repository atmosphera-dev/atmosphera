import QtQuick
import "RetryWaits.js" as Waits

// Triggers another try after a failure. Each wait is twice the one before, up
// to a limit, and reset() starts over. Nothing runs while everything works.
Timer {
  id: root

  property int nextWait: Waits.FIRST

  // limit: the longest wait for this kind of failure, in ms.
  function schedule(limit: int): void {
    const waits = Waits.retryWaits(nextWait, limit);
    interval = waits.now;
    nextWait = waits.next;
    restart();
  }

  function reset(): void {
    stop();
    nextWait = Waits.FIRST;
  }
}
