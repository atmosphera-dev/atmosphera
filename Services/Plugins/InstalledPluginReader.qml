import QtQuick
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/PluginEntryPath.js" as EntryPath
import "../../Helpers/PluginInstallDirectory.js" as InstallDirectory

// Read-only view of installed plugins for a process that does not start the
// registry. It never writes, moves or updates an install.
Process {
  id: root
  required property string pluginsDir
  property var _keys: []
  // Each plugin: { key, dir, manifest }. Plugins without a usable folder are left out.
  signal listed(var plugins)

  function read(keys) {
    root._keys = InstallDirectory.installKeys(keys);
    root.command = InstallDirectory.listCommand(root.pluginsDir, root._keys);
    root.running = true;
  }

  // Hands over the text of the file that an entry point of the plugin's
  // manifest names, or null when it can't be read or is not inside the
  // plugin's folder.
  function readFile(plugin, entry, complete) {
    const named = EntryPath.parse(entry);
    if (!named) {
      complete(null);
      return;
    }
    OwnedProcess.run(root, InstallDirectory.readCommand(plugin.dir, named.path), null, result => complete(result.success ? result.stdout : null));
  }

  stdout: StdioCollector {
    id: output
  }
  onExited: root.listed(InstallDirectory.installed(root.pluginsDir, root._keys, output.text))
}
