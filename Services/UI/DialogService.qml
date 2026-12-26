pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/DialogFields.js" as DialogFields
import qs.Commons
import qs.Services.UI

// A request is identified by its reply path, which every caller makes for itself.
Singleton {
  id: root

  // The panel that shows this request closes it.
  signal cancelRequested(string replyPath)

  function alert(question: string, replyPath: string) {
    var panel = PanelService.getPanel("dialogPanel", Quickshell.screens[0]);
    if (panel) {
      panel.showFor(0, question, "", replyPath);
    } else {
      replyEmpty(replyPath, "Dialog panel not available");
    }
  }

  function confirm(question: string, replyPath: string) {
    var panel = PanelService.getPanel("dialogPanel", Quickshell.screens[0]);
    if (panel) {
      panel.showFor(1, question, "", replyPath);
    } else {
      replyEmpty(replyPath, "Dialog panel not available");
    }
  }

  function prompt(question: string, replyPath: string, defaultText: string) {
    var panel = PanelService.getPanel("dialogPanel", Quickshell.screens[0]);
    if (panel) {
      panel.showFor(2, question, defaultText || "", replyPath);
    } else {
      replyEmpty(replyPath, "Dialog panel not available");
    }
  }

  function survey(question: string, b64fields: string, replyPath: string) {
    const fields = DialogFields.read(b64fields, Qt.atob);
    if (!fields) {
      replyEmpty(replyPath, "Malformed survey fields");
      return;
    }
    var panel = PanelService.getPanel("dialogPanel", Quickshell.screens[0]);
    if (panel) {
      panel.showFor(3, question, fields, replyPath);
    } else {
      replyEmpty(replyPath, "Dialog panel not available");
    }
  }

  function cancel(replyPath: string) {
    cancelRequested(replyPath);
  }

  // The caller waits for a reply, so it gets the same empty one as for Cancel.
  function replyEmpty(replyPath: string, reason: string) {
    Logger.w("IPC", reason + ", sending empty reply");
    sendReply(replyPath, "");
  }

  // Detached, because a caller can take its time to read. The program gives up
  // on a caller that never does.
  function sendReply(replyPath: string, text: string) {
    Quickshell.execDetached(["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/dialog/dialog-reply.py", text, replyPath]);
  }
}
