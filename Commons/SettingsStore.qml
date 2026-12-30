import ConfigQml 1.0
import QtQuick
import Quickshell
import "../Helpers/PluginSourceIdentity.js" as SourceIdentity
import "Migrations/SettingsDiagnosticsSource.js" as DiagnosticsSource
import "Migrations/SettingsMigrationSource.js" as MigrationSource

// The sole main preference owner. All declarations are complete before the
// worker starts; registry updates change projections, never persistence intent.
ConfigStore {
  id: root
  readonly property var inputPaths: mainSchema.valuePaths
  readonly property string localDiskSource: SourceIdentity.sourceHash(SourceIdentity.builtinUrl(SourceIdentity.systemShellDir(Quickshell.shellDir, Quickshell.env("ATMOSPHERA_SYSTEM_SHELL_DIR")))) + ":local-disk"
  required property string legacyFile
  required property string overridesDirectory
  required property string evidencePath
  required property string homeDirectory
  required property string defaultFont
  required property string fixedFont
  property bool readOnly: false
  // A pre-shell reader must not turn a failed read into an admitted default
  // or write evidence. It needs only one generation, never a live watcher.
  property bool readOnlySnapshot: false
  autoSave: !readOnly && !readOnlySnapshot
  autoSaveInterval: 500
  evidenceDirectory: evidencePath
  observedPaths: [["bindings", "environment"]]
  schema: SettingsSchema {
    id: mainSchema
    homeDirectory: root.homeDirectory
    defaultFont: root.defaultFont
    fixedFont: root.fixedFont
  }
  property SettingsSources declarations: SettingsSources {
    settingsFile: root.legacyFile
    overridesDirectory: root.overridesDirectory
    readOnly: root.readOnly || root.readOnlySnapshot
    readOnlySnapshot: root.readOnlySnapshot
  }
  property SettingsRecordListPolicies policies: SettingsRecordListPolicies {}
  sources: declarations.sources
  recordListPolicies: policies.policies
  projections: [
    ConfigProjection {
      projectionId: "settings-migrations"
      sourceIds: ["legacy", "wallpaper", "bar", "dock"]
      metadata: ({
                   localDiskSource: root.localDiskSource
                 })
      transform: MigrationSource.transform
    },
    ConfigProjection {
      projectionId: "settings-diagnostics"
      sourceIds: mainSchema.sourceIds
      metadata: ({
                   groups: mainSchema.groupFields,
                   consumed: MigrationSource.consumed
                 })
      transform: DiagnosticsSource.transform
    }
  ]
}
