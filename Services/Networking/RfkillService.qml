pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/RfkillQueue.js" as RfkillQueue

// The only writer of the kernel's radio blocks. Commands run one at a time in the
// order the user asked, so an older one can't undo a newer one by finishing late.
Singleton {
  id: root

  property var _running: null
  property var _waiting: []

  // radio is an rfkill type or "all". complete gets the result of the command.
  function setBlocked(radio, blocked, complete) {
    root._waiting = RfkillQueue.add(root._waiting, {
                                      radio: radio,
                                      blocked: blocked,
                                      callers: [complete]
                                    });
    root._startNext();
  }

  function _startNext() {
    if (root._running || root._waiting.length === 0)
      return;
    const request = root._waiting[0];
    root._waiting = root._waiting.slice(1);
    root._running = request;
    OwnedProcess.run(root, ["timeout", "--kill-after=5s", "10s", "rfkill", request.blocked ? "block" : "unblock", request.radio], null, function (result) {
      root._finished(request, result);
    });
  }

  function _finished(request, result) {
    root._running = null;
    root._startNext();
    for (const complete of request.callers)
      complete(result);
  }
}
