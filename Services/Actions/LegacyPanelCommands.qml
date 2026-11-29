pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services

Singleton {
  id: root

  readonly property bool ready: _ready
  property bool _ready: false
  property var _entries: []

  function normalize(command) {
    const tokens = /^atmosphera[ \t]+ipc[ \t]+(\w+)[ \t]+(\w+)$/.exec(command);
    const entry = tokens && _entries.find(row => row.target === tokens[1] && row.method === tokens[2]);
    return entry ? "atmosphera ipc plugin " + entry.panelMethod + " " + entry.pluginId : command;
  }

  function pickerActions(manifest) {
    if (manifest.actions !== undefined || !manifest.entryPoints?.panel || typeof manifest.version !== "string" || !Version.releaseVersion(manifest.version))
      return [];
    return _entries.filter(row => row.picker && row.pluginId === manifest.id && Version.compareVersions(manifest.version, row.minVersion) >= 0 && Version.compareVersions(manifest.version, row.maxVersion) <= 0).map(row => row.picker);
  }

  function parse(text) {
    const entries = [];
    const aliases = new Set();
    const lines = text.split("\n");
    for (let index = 0; index < lines.length; ++index) {
      const line = lines[index];
      if (line.startsWith("#") || !line.trim())
        continue;
      const fields = line.split("\t");
      const [target, method, panelMethod, pluginId, minVersion, maxVersion, label, description, icon] = fields;
      const alias = target + " " + method;
      const error = "Invalid legacy panel command on line " + (index + 1);
      if ((fields.length !== 4 && fields.length !== 9) || !/^\w+$/.test(target) || !/^\w+$/.test(method) || !/^[a-zA-Z0-9_-]+$/.test(pluginId) || !/^(open|toggle|close)Panel$/.test(panelMethod) || aliases.has(alias))
        throw new Error(error);
      aliases.add(alias);
      let picker = null;
      if (fields.length === 9) {
        if (!Version.releaseVersion(minVersion) || !Version.releaseVersion(maxVersion) || Version.compareVersions(minVersion, maxVersion) > 0 || !label.trim() || !description.trim() || !icon.trim())
          throw new Error(error);
        picker = {
          id: method,
          panel: panelMethod.slice(0, -5),
          label: label,
          description: description,
          icon: icon
        };
      }
      entries.push({
                     target: target,
                     method: method,
                     panelMethod: panelMethod,
                     pluginId: pluginId,
                     minVersion: minVersion,
                     maxVersion: maxVersion,
                     picker: picker
                   });
    }
    return entries;
  }

  FileView {
    path: Quickshell.shellDir + "/Assets/Actions/legacy-panel-commands.tsv"
    preload: true
    onLoaded: {
      try {
        root._entries = root.parse(text());
      } catch (error) {
        root._entries = [];
        Logger.e("LegacyPanelCommands", String(error));
      }
      root._ready = true;
    }
    onLoadFailed: {
      Logger.e("LegacyPanelCommands", "Could not load the legacy panel command table");
      root._ready = true;
    }
  }
}
