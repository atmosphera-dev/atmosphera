pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/PluginEntryPath.js" as EntryPath
import qs.Commons

Singleton {
  id: root

  property var iconSets: ({})
  property var activeOrder: []
  property var resolved: ({})

  Component {
    id: pluginFont

    FontLoader {}
  }

  // Register a plugin's icon set
  function register(pluginId, manifestData, pluginDir, urlFor) {
    var entry = {
      pluginId: pluginId,
      manifest: manifestData,
      dir: pluginDir,
      urlFor: urlFor,
      fontName: ""
    };

    // Load the plugin's font if declared
    if (manifestData && manifestData.font && manifestData.font.file) {
      var fontPath = root._assetUrl(entry, manifestData.font.file);
      entry._fontLoader = pluginFont.createObject(root, {
                                                    source: fontPath
                                                  });
      if (!entry._fontLoader)
        throw new Error("Could not create plugin font loader");
      entry._fontLoader.statusChanged.connect(function () {
        if (root.iconSets[pluginId] === entry && entry._fontLoader.status === FontLoader.Ready) {
          entry.fontName = entry._fontLoader.name;
          root.rebuildResolved();
        }
      });
      if (entry._fontLoader.status === FontLoader.Ready)
        entry.fontName = entry._fontLoader.name;
    }

    var nextIconSets = Object.assign({}, root.iconSets);
    nextIconSets[pluginId] = entry;
    root.iconSets = nextIconSets;
    root._rebuildOrder();
    root.rebuildResolved();
    Logger.i("IconRegistry", "Registered icon set:", pluginId);
  }

  // The URL of a file that a set names, or "" when the name leads out of the set.
  function _assetUrl(set, relPath) {
    if (!EntryPath.staysInside(relPath)) {
      Logger.w("IconRegistry", "Refused a file name outside the icon set of", set.pluginId + ":", JSON.stringify(relPath));
      return "";
    }
    if (set.urlFor)
      return set.urlFor(relPath);
    // Standalone locker and fixture registrations use a local directory.
    return EntryPath.fileUrl(set.dir + "/" + relPath);
  }

  // Unregister a plugin's icon set
  function unregister(pluginId) {
    var entry = root.iconSets[pluginId];
    if (entry && entry._fontLoader) {
      entry._fontLoader.destroy();
    }
    var nextIconSets = Object.assign({}, root.iconSets);
    delete nextIconSets[pluginId];
    root.iconSets = nextIconSets;
    root._rebuildOrder();
    root.rebuildResolved();
    Logger.i("IconRegistry", "Unregistered icon set:", pluginId);
  }

  // Resolve a single icon by name (falls back to bundled font)
  function resolve(iconId) {
    for (var i = 0; i < root.activeOrder.length; i++) {
      var setId = root.activeOrder[i];
      var set = root.iconSets[setId];
      if (!set || !set.manifest || !set.manifest.icons)
        continue;

      // Check if there's an alias map for this set
      var targetName = iconId;
      if (set.manifest.aliases && set.manifest.aliases[iconId] !== undefined) {
        targetName = set.manifest.aliases[iconId];
      }

      var entry = set.manifest.icons[targetName];
      if (!entry)
        continue;
      return root._resolveEntry(entry, set);
    }
    return null;
  }

  // Rebuild the resolved map from all active icon sets
  function rebuildResolved() {
    var newResolved = {};
    for (var si = 0; si < root.activeOrder.length; si++) {
      var setId = root.activeOrder[si];
      var set = root.iconSets[setId];
      if (!set || !set.manifest || !set.manifest.icons)
        continue;

      var iconKeys = Object.keys(set.manifest.icons);
      for (var ki = 0; ki < iconKeys.length; ki++) {
        var iconKey = iconKeys[ki];
        if (newResolved[iconKey] !== undefined)
          continue; // higher-priority set already resolved this key
        var iconEntry = set.manifest.icons[iconKey];
        newResolved[iconKey] = root._resolveEntry(iconEntry, set);
      }
    }
    root.resolved = newResolved;
    root.resolvedChanged();
  }

  // Translate an icon entry to a usable form
  function _resolveEntry(entry, ownPlugin) {
    var p = ownPlugin;
    if (entry.plugin) {
      p = root.iconSets[entry.plugin];
      if (!p) {
        // Try matching by bare plugin ID (strip hash prefix)
        for (var key in root.iconSets) {
          if (root._barePluginId(key) === entry.plugin) {
            p = root.iconSets[key];
            break;
          }
        }
      }
      if (!p) {
        Logger.w("IconRegistry", "Plugin not found:", entry.plugin);
        return null;
      }
    }

    if (entry.codepoint) {
      return {
        type: "font",
        char: String.fromCodePoint(parseInt(entry.codepoint, 16)),
        fontFamily: p && p.fontName ? p.fontName : (Icons.fontFamily || "")
      };
    }
    if (entry.filename) {
      const source = root._assetUrl(p, entry.filename);
      return source === "" ? null : {
                               type: "svg",
                               source: source
                             };
    }

    Logger.w("IconRegistry", "Invalid entry for", ownPlugin.pluginId, ": no codepoint or filename");
    return null;
  }

  // User-controlled priority (persisted in settings)
  function setSetOrder(keys) {
    Settings.data.icons.setOrder = [];
    var newOrder = [];
    for (var i = 0; i < keys.length; i++) {
      newOrder.push(keys[i]);
    }
    Settings.data.icons.setOrder = newOrder;
    root._rebuildOrder();
    root.rebuildResolved();
  }

  // Build resolution order: user setOrder first, then unlisted sets
  // with the default tiebreak (custom-icon-set > others > atmosphera floor).
  function _rebuildOrder() {
    var all = Object.keys(root.iconSets);
    var userOrder = Settings.data.icons.setOrder || [];
    var ordered = {};
    var result = [];

    for (var ui = 0; ui < userOrder.length; ui++) {
      var key = userOrder[ui];
      if (root.iconSets[key] !== undefined) {
        result.push(key);
        ordered[key] = true;
      }
    }

    var tail = [];
    var customTail = [];
    var floor = [];
    for (var i = 0; i < all.length; i++) {
      var id = all[i];
      if (ordered[id]) {
        continue;
      }
      var bareId = root._barePluginId(id);
      if (bareId === "atmosphera-icons") {
        floor.push(id);
      } else if (bareId === "custom-icon-set") {
        customTail.push(id);
      } else {
        tail.push(id);
      }
    }

    root.activeOrder = result.concat(customTail).concat(tail).concat(floor);
  }

  function _barePluginId(key) {
    var ci = key.indexOf(":");
    if (ci > 0 && ci <= 6) {
      return key.substring(ci + 1);
    }
    return key;
  }

  Connections {
    target: Settings.data.icons
    function onSetOrderChanged() {
      root._rebuildOrder();
      root.rebuildResolved();
    }
  }
}
