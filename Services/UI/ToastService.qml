pragma Singleton

import QtQuick
import Quickshell

Singleton {
  id: root
  readonly property HostToastDispatcher host: HostToastDispatcher {}

  // Simple signal-based notification system
  // actionLabel: optional label for clickable action link
  // actionCallback: optional function to call when action is clicked
  signal notify(string title, string description, string icon, string type, int duration, string actionLabel, var actionCallback)
  signal dismiss

  // Convenience methods
  function showNotice(title, description = "", icon = "", duration = 3000, actionLabel = "", actionCallback = null) {
    notify(title, description, icon, "notice", duration, actionLabel, actionCallback);
  }

  // Named fields: a warning takes a duration where a notice takes an icon.
  // request: {title, description, durationMs, action: {label, onTriggered}}
  function showWarningRequest(request) {
    const {
      title,
      description = "",
      durationMs = 4000,
      action = {}
    } = request;
    const {
      label = "",
      onTriggered = null
    } = action;
    notify(title, description, "", "warning", durationMs, label, onTriggered);
  }

  function showWarning(title, description, duration, actionLabel, actionCallback) {
    showWarningRequest({
                         "title": title,
                         "description": description,
                         "durationMs": duration,
                         "action": {
                           "label": actionLabel,
                           "onTriggered": actionCallback
                         }
                       });
  }

  function showError(title, description = "", duration = 6000, actionLabel = "", actionCallback = null) {
    notify(title, description, "", "error", duration, actionLabel, actionCallback);
  }

  function dismissToast() {
    dismiss();
  }
}
