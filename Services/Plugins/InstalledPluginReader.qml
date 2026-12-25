import QtQuick
import Quickshell.Io
import "../../Helpers/PluginInstallDirectory.js" as InstallDirectory

// Read-only view of installed plugins for a process that does not start the
// registry. It never writes, moves or updates an install.
Process {
  id: root
  required property string pluginsDir
  // Each plugin: { key, dir, manifest }. Plugins without a usable folder are left out.
  signal listed(var plugins)

  function read(keys) {
    root.command = InstallDirectory.listCommand(root.pluginsDir, keys);
    root.running = true;
  }

  stdout: StdioCollector {
    id: output
  }
  onExited: root.listed(InstallDirectory.installed(root.pluginsDir, output.text))
}
