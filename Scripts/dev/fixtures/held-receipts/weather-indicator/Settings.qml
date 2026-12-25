import QtQuick

// Keeps its own copy of the value and saves it on Apply.
Item {
  id: root
  required property var pluginApi
  property var value: pluginApi.pluginSettings.label
  readonly property bool settingsDirty: value !== pluginApi.initialSettings.label
  property bool actionPending: false

  function saveSettings() {
    actionPending = true;
    pluginApi.field("label").set(value);
    pluginApi.saveSettings();
  }

  // Acts once, and only when the saved value can be read back.
  Connections {
    target: root.pluginApi
    function onSettingsCompleted(result) {
      if (!root.actionPending || !["saved", "nothing_to_save"].includes(result?.status) || result.refreshState !== "current")
        return;
      root.actionPending = false;
      root.pluginApi.withCurrentScreen(screen => root.pluginApi.closePanel(screen));
    }
  }
}
