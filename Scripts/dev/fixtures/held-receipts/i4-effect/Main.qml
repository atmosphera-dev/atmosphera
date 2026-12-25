import QtQml

// Counts what the settings page asked for, and the value it saw then.
QtObject {
  required property var pluginApi
  property var enabled: null
  property int _i4EffectCount: 0
  property var _i4EffectValue: null

  function apply() {
    enabled = pluginApi.pluginSettings.label;
    _i4EffectValue = enabled;
    _i4EffectCount++;
  }
}
