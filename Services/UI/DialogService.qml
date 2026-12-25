pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/DialogFields.js" as DialogFields
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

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

  // The caller waits for a reply, so it gets the same empty one as for Cancel.
  function replyEmpty(replyPath: string, reason: string) {
    Logger.w("IPC", reason + ", sending empty reply");
    sendReply(replyPath, "");
  }

  // Opening a caller's pipe blocks until somebody reads it, and a caller that
  // gave up never will. Only that wait is limited: once a reader is there, the
  // whole reply is written, as a cut one would look like a complete answer.
  readonly property string _replyScript: "(sleep 5; kill $$) & { kill $!; printf '%s' \"$1\"; } > \"$2\" || kill $!"

  function sendReply(replyPath: string, text: string) {
    Quickshell.execDetached(["sh", "-c", _replyScript, "dialog-reply", text, replyPath]);
  }
}
