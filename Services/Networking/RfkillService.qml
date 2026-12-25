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

  // radio is an rfkill type or "all". caller.wanted() is asked just before the command
  // starts, and caller.complete() gets its result.
  function setBlocked(radio, blocked, caller) {
    root._waiting = RfkillQueue.add(root._waiting, {
                                      radio: radio,
                                      blocked: blocked,
                                      callers: [caller]
                                    });
    root._startNext();
  }

  // What the commands that wait or run will leave: blocked, unblocked, or null for no change.
  function asked(radio) {
    const running = root._running ? [root._running] : [];
    return RfkillQueue.asked(running.concat(root._waiting), radio);
  }

  function _startNext() {
    if (root._running)
      return;
    const {
      request,
      waiting
    } = RfkillQueue.next(root._waiting);
    root._running = request;
    root._waiting = waiting;
    if (!request)
      return;
    OwnedProcess.run(root, ["timeout", "--kill-after=5s", "10s", "rfkill", request.blocked ? "block" : "unblock", request.radio], null, function (result) {
      root._finished(request, result);
    });
  }

  function _finished(request, result) {
    root._running = null;
    root._startNext();
    for (const caller of request.callers)
      caller.complete(result);
  }
}
