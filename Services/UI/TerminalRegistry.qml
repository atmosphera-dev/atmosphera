pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/TerminalRegistryData.js" as TerminalRegistryData
import qs.Commons

Singleton {
  id: root

  // Merged terminals: bundled + user override
  property var terminals: ({})

  // Paths
  readonly property string bundledFile: Quickshell.shellDir + "/Assets/terminals.json"
  readonly property string userFile: Settings.configDir + "terminals.json"

  FileView {
    id: bundledView
    path: root.bundledFile
    onLoaded: function () {
      root.loadTerminals();
    }
  }

  FileView {
    id: userView
    path: root.userFile
    onLoaded: function () {
      root.loadTerminals();
    }
  }

  function init() {
    Logger.i("TerminalRegistry", "Service started");
    loadTerminals();
  }

  function loadTerminals() {
    terminals = TerminalRegistryData.merge([_read("bundled", bundledView.text()), _read("user", userView.text())]);
    Logger.d("TerminalRegistry", "Loaded", Object.keys(terminals).length, "terminal definitions");
  }

  function _read(source, text) {
    const file = TerminalRegistryData.read(text);
    if (file.problems.length > 0)
      Logger.w("TerminalRegistry", "Ignored", file.problems.length, "bad entries in the", source, "terminals.json:", file.problems.join(", "));
    return file.entries;
  }

  function hasTerminal(appId) {
    return TerminalRegistryData.has(root.terminals, appId);
  }

  // Get default run flags for a terminal (prefill for the params field).
  // Returns [] for unknown appIds — callers don't need a separate membership check.
  function defaultRunArgs(appId) {
    return TerminalRegistryData.runArgs(root.terminals, appId);
  }

  // Get the native working-directory flag for a terminal (e.g. "--directory" for kitty).
  // Returns "" for terminals without native support (xterm, st, etc.).
  function workingDirectoryArg(appId) {
    return TerminalRegistryData.workingDirectoryArg(root.terminals, appId);
  }

  // Get list of terminals that are actually installed on the system.
  // Each result: { id (desktop-entry key), name }
  function getInstalledTerminals() {
    return TerminalRegistryData.installed(root.terminals, id => !!DesktopEntries.byId(id));
  }
}
