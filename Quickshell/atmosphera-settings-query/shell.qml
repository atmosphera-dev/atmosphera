//@ pragma ShellId app.atmosphera.SettingsQuery
import ConfigQml 1.0
import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  SettingsStore {
    id: store
    readOnlySnapshot: true
    legacyFile: SettingsPaths.settingsFile
    overridesDirectory: SettingsPaths.overridesDir.slice(0, -1)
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
