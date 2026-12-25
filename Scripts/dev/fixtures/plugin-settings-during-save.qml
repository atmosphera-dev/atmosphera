import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Plugins

// The settings of a plugin are opened while one of its values is being saved.
ShellRoot {
  id: root
  readonly property string directory: Quickshell.env("PLUGIN_DIRECTORY")
  readonly property var manifest: JSON.parse(Quickshell.env("PLUGIN_MANIFEST"))
  property var api: null
  property var editor: null
  property string applied: ""

  FixtureSteps {
    id: steps
  }

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: Item {
      Component.onCompleted: root.begin()
    }
  }

  function publish(owner): void {
    const created = Service.createPluginAPI("small", manifest, owner, {}, {}, {});
    PluginLifecycleFixture.replace({
                                     small: {
                                       api: created
                                     }
                                   });
    api = created;
  }

  function begin(): void {
    steps.start([
                  {
                    name: "the plugin's settings are read",
                    act: () => {
                      Registry.installedPlugins = {
                        small: root.manifest
                      };
                      Service._openSettingsOwner("small", owner => root.publish(owner), root.directory);
                    },
                    until: () => root.api?.pluginSettings?.count === 1
                  },
                  {
                    name: "an editor asked for during a save opens with the new value",
                    act: () => {
                      root.api.pluginSettings.count = 2;
                      root.api.saveSettings();
                      root.editor = root.api.createSettingsEditor();
                    },
                    until: () => root.editor !== null && root.editor.ready && root.editor.values.count === 2,
                    detail: () => [root.editor !== null, root.editor?.error ?? ""]
  },
                {
                  name: "its change is saved",
                  act: () => {
                    root.editor.setField("count", 3);
                    root.editor.apply(root.editor.values, result => root.applied = result.status);
                  },
                  until: () => root.applied === "saved" && root.api.pluginSettings.count === 3,
                  detail: () => [root.applied, root.api.pluginSettings.count]
  },
                {
                  name: "an editor closed before it opened stays closed",
                  act: () => {
                    root.editor.discard();
                    root.editor = null;
                    root.api.pluginSettings.count = 4;
                    root.api.createSettingsEditor().discard();
                    root.editor = root.api.createSettingsEditor();
                  },
                  until: () => root.editor.ready && root.editor.values.count === 4
                }
                ]);
  }
}
