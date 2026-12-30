import QtQuick

// A request/dialog child, unlike the engine-global Qt.callLater queue. Loader
// unload clears the Timer's signal context before the objects are deleted.
Timer {
  id: root
  interval: 0
  repeat: false
  property var _pending: []
  property bool _alive: true

  // A signal handler gives each call its own QML error boundary. Qt logs an
  // uncaught exception with its source location, without aborting the batch.
  signal invoke(var callback, var args)
  onInvoke: (callback, args) => callback.apply(undefined, args)

  function enqueue(callback, ...args) {
    if (!_alive)
      return;
    // Like Qt.callLater: a duplicate moves last and takes the newest arguments.
    _pending = _pending.filter(call => call.callback !== callback).concat([
                                                                            {
                                                                              callback: callback,
                                                                              args: args
                                                                            }
                                                                          ]);
    if (!running)
      start();
  }

  function _drain() {
    var batch = _pending;
    _pending = [];
    // Work queued by a callback belongs to the next event, not this batch.
    for (var call of batch) {
      if (!_alive)
        break;
      invoke(call.callback, call.args);
    }
  }

  function _retire() {
    _alive = false;
    _pending = [];
    stop();
  }

  onTriggered: _drain()
  Component.onDestruction: _retire()
}
