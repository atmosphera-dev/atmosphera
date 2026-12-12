//@ pragma ShellId app.atmosphera.SettingsQuery
import ConfigQml 1.0
import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  id: root
  readonly property bool resolveProfile: Quickshell.env("ATMOSPHERA_QUERY_PROFILE") === "1"

  function reportProfile() {
    console.info("ATMOSPHERA_HELPER_PROFILE:" + JSON.stringify(SettingsPaths.helperProfile));
    Qt.exit(0);
  }

  Component.onCompleted: {
    if (root.resolveProfile)
      Qt.callLater(root.reportProfile);
  }

  Loader {
    active: !root.resolveProfile
    sourceComponent: SettingsStore {
      id: store
      readOnlySnapshot: true
      legacyFile: Quickshell.env("ATMOSPHERA_QUERY_SETTINGS_FILE")
      overridesDirectory: Quickshell.env("ATMOSPHERA_QUERY_OVERRIDES_DIR")
      evidencePath: ""
      homeDirectory: Quickshell.env("HOME")
      defaultFont: Application.font.family
      fixedFont: "monospace"

      onStatusChanged: {
        if (ready)
          Qt.callLater(finishManagementQuery);
        else if (status === ConfigStore.Error)
          Qt.callLater(Qt.exit, 2);
      }

      function finishManagementQuery() {
        const manages = values.inputMethod.launchFcitx5 === true;
        close(result => Qt.exit(result.status === "failed" ? 2 : manages ? 20 : 0));
      }
    }
  }
}
