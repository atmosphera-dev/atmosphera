pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import "AsyncLease.js" as AsyncLease

Scope {
  id: root

  signal started(var command)
  signal failed(string error)
  readonly property var state: _state
  property var _state: ({
                          phase: "idle",
                          error: ""
                        })
  readonly property var _endpoint: ({
                                      key: "foreground child"
                                    })
  readonly property var _lease: AsyncLease.create({
                                                    acquire: root.acquire,
                                                    release: root.release,
                                                    changed: root.publish
                                                  })
  property int _replacement: 0

  function publish(snapshot) {
    const previous = _state;
    _state = snapshot;
    if (snapshot.error && (previous.error !== snapshot.error || previous.phase !== snapshot.phase))
      failed(snapshot.error);
  }

  function setCommand(command, replace = false) {
    if (replace)
      _replacement++;
    const spec = command ? {
                             key: JSON.stringify([_replacement, command]),
                             command: command.slice()
                           } : null;
    _lease.update(_endpoint, spec);
  }

  function retry() {
    _lease.retry();
  }

  function acquire(ticket, endpoint, spec, settle) {
    const child = childFactory.createObject(root, {
                                              command: spec.command
                                            });
    if (!child) {
      settle("gone", "Could not create foreground child");
      return null;
    }
    let didStart = false;
    let terminal = false;
    function finish(reason) {
      if (terminal)
        return;
      terminal = true;
      child.destroy();
      if (didStart)
        root._lease.resourceGone(ticket, reason);
      else
        settle("gone", reason);
    }
    function observeStart() {
      didStart = true;
      settle("held", child);
      if (root._lease.state().current)
        root.started(spec.command);
    }
    function observeExit(code, status) {
      finish(spec.command[0] + " exited (code " + code + ", status " + status + ")");
    }
    function observeStartFailure() {
      // Quickshell emits runningChanged while becoming stopped on
      // FailedToStart; a deferred start does not emit a running change.
      if (!didStart && !child.running)
        finish("Could not start " + spec.command[0]);
    }
    function withdraw() {
      if (terminal)
        return;
      child.running = false;
      if (!child.running && !didStart)
        finish("Deferred child launch withdrawn");
    }
    child.started.connect(observeStart);
    child.exited.connect(observeExit);
    child.runningChanged.connect(observeStartFailure);
    child.running = true;
    return withdraw;
  }

  function release(ticket, endpoint, child, settle) {
    // Quickshell withdraws any start latch and terminates this QProcess.
    // Only the observer of this exact child's exit settles the lease.
    child.running = false;
  }

  Component {
    id: childFactory
    Process {}
  }

  Component.onDestruction: _lease.retire()
}
