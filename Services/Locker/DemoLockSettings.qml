import ConfigQml 1.0
import QtQuick
import "../../Helpers/DemoLockSelection.js" as DemoLockSelection

// What the user chose for the bundled demo lock screen, read the way the shell's
// plugin settings are, without the plugin system the locker doesn't start.
// It never writes a setting. A damaged file counts as absent, as in the shell;
// `evidenceDirectory` is where ConfigQml keeps a copy of it.
QtObject {
  id: root

  required property string configDir
  required property string evidenceDirectory
  // The demo's exact plugin key, or "" for any other lock screen.
  readonly property string key: _key
  // Nothing is left to wait for, whether the settings could be read or not.
  readonly property bool settled: _store === null || _store.ready || _store.status === ConfigStore.Error
  readonly property bool ready: _store?.ready ?? false
  readonly property string error: _store?.error ?? ""
  readonly property var values: ready ? _store.values.settings : null

  property string _key: ""
  readonly property var _files: DemoLockSelection.settingsFiles(configDir, _key)
  readonly property ConfigStore _store: _loader.item as ConfigStore
  readonly property Loader _loader: Loader {
    active: root._key !== ""
    sourceComponent: ConfigStore {
      autoSave: false
      evidenceDirectory: root.evidenceDirectory
      schema: DemoLockSettingsSchema {}
      sources: [
        JsonFileSource {
          sourceId: "legacy"
          layerId: "legacy"
          prefix: ["settings"]
          path: root._files.legacy
          writable: false
          fallbackFor: "settings"
          optional: true
          watchMode: JsonFileSource.Live
          unknownData: JsonFileSource.Preserve
          startupErrorPolicy: JsonFileSource.SkipProjectionRetainError
        },
        JsonFileSource {
          sourceId: "settings"
          layerId: "user"
          prefix: ["settings"]
          path: root._files.user
          writable: false
          optional: true
          watchMode: JsonFileSource.Live
          unknownData: JsonFileSource.Preserve
          startupErrorPolicy: JsonFileSource.SkipProjectionRetainError
        }
      ]
    }
  }

  // The first demo selected stays for the whole lock: a later choice changes
  // neither the lock screen nor whose settings it follows.
  function select(selection) {
    if (_key === "")
      _key = DemoLockSelection.demoKey(selection);
  }
}
