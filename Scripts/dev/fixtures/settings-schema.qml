import ConfigQml 1.0
import QtQuick
import Quickshell
import "../../../Helpers/SettingsDefaults.js" as Reference
// The regression runner copies this inert entrypoint to the shell root.
import qs.Commons as Main

ShellRoot {
  id: root

  // What differs between the settings files and the shell's own sections: a file that is lost, unknown, doubled or misrouted.
  function sourceProblems(sources, sections) {
    var expected = ["legacy"].concat(sections);
    var found = sources.map(source => source.sourceId);
    var problems = expected.filter(id => found.indexOf(id) === -1).map(id => "lost " + id);
    sources.forEach((source, index) => {
      var id = source.sourceId;
      var legacy = id === "legacy";
      if (expected.indexOf(id) === -1 || found.indexOf(id) !== index)
        problems.push("unexpected " + id);
      else if (source.path !== (legacy ? routes.settingsFile : routes.overridesDirectory + "/" + id + ".json") || source.writable === legacy || Array.from(source.prefix).join("/") !== (legacy ? "" : id))
        problems.push("misrouted " + id);
    });
    return problems;
  }

  Main.SettingsSources {
    id: routes
    settingsFile: "/not-opened/legacy.json"
    overridesDirectory: "/not-opened/settings"
  }

  ConfigStore {
    id: store
    schema: Main.SettingsSchema {
      homeDirectory: "/inert/home"
      defaultFont: "Test Sans"
      fixedFont: "Test Mono"
    }
    autoSave: false
    sources: [
      MemorySource {}
    ]
    onReadyChanged: {
      if (!ready)
        return;
      if (values.settingsVersion !== 67 || values.general.avatarImage !== "/inert/home/.face" || values.wallpaper.directory !== "/inert/home/Pictures/Wallpapers" || values.ui.fontDefault !== "Test Sans" || values.ui.fontFixed !== "Test Mono")
        throw new Error("resolved construction defaults mismatch");
      if (Reference.defaultValue(["settingsVersion"]) !== 0 || Reference.defaultValue(["general", "avatarImage"]) !== "" || !Object.isFrozen(Reference.defaults.bar.widgets.left))
        throw new Error("reference defaults are not immutable/unpatched");
      var sections = Object.keys(Reference.defaults).filter(key => key !== "settingsVersion");
      var sources = Array.from(routes.sources);
      var problems = root.sourceProblems(sources, sections);
      if (sections.length === 0 || sources[0].sourceId !== "legacy" || problems.length)
        throw new Error("source topology mismatch: " + problems.join(", "));
      var lost = sources.pop().sourceId;
      if (root.sourceProblems(sources, sections).join() !== "lost " + lost || root.sourceProblems(sources.concat(sources[1]), sections.slice(0, -1)).length === 0)
        throw new Error("a lost or doubled source went unnoticed");
      values.bar.widgets.left = [
            {
              "id": "Repeated",
              "pluginPayload": {
                "arbitrary": [1, false,
                  {
                    "nested": "owned"
                  }
                ]
              }
            },
            {
              "id": "Repeated"
            }
          ];
      if (values.bar.widgets.left.length !== 2 || values.bar.widgets.left[0].pluginPayload.arbitrary[2].nested !== "owned")
        throw new Error("repeat IDs/unknown payload not preserved");
      values.bar.fontScale = 1.25;
      var rejected = 0;
      try {
        values.bar.widgetSpacing = 2147483648;
      } catch (error) {
        rejected++;
      }
      try {
        values.wallpaper.fillColor = "not-a-color";
      } catch (error) {
        rejected++;
      }
      if (rejected !== 2 || values.bar.fontScale !== 1.25 || values.bar.widgetSpacing !== 6 || values.wallpaper.fillColor !== "#000000")
        throw new Error("schema admission mismatch");
      console.log("SETTINGS_SCHEMA_QML: PASS");
      Qt.quit();
    }
  }

  Timer {
    interval: 10000
    running: true
    onTriggered: Qt.exit(1)
  }
}
