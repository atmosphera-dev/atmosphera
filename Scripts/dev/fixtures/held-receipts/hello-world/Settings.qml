import QtQuick

// Keeps its own copy of the value and saves it on Apply.
Item {
  id: root
  required property var pluginApi
  property var valueMessage: pluginApi.pluginSettings.message
  readonly property bool settingsDirty: valueMessage !== pluginApi.initialSettings.message

  function saveSettings() {
    pluginApi.field("message").set(valueMessage);
    pluginApi.saveSettings();
  }
}
