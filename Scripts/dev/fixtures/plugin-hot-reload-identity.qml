import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Scripts.dev.fixtures
import qs.Services.Plugins
import qs.Services.UI

// Two copies of one plugin are installed. Each reload button is for its own copy.
ShellRoot {
  id: root

  readonly property string plain: Quickshell.env("TWIN_PLAIN")
  readonly property string sourced: Quickshell.env("TWIN_SOURCED")
  readonly property string edited: Quickshell.env("TWIN_EDITED")
  property int plainGeneration: -1

  SettingsBootstrap {}

  Window {
    id: surface
    visible: true
    width: 900
    height: 900
    InstalledSubTab {
      id: installed
      width: 850
    }
  }

  Component.onCompleted: Service.pluginContainer = surface.contentItem

  Loader {
    active: Settings.isLoaded && Service.pluginsFullyLoaded
    onLoaded: steps.start(root.plan())
    sourceComponent: Item {}
  }

  FixtureSteps {
    id: steps
  }

  function find(item: var, matches: var): var {
    if (!item || matches(item))
      return item ?? null;
    for (const child of Array.from(item.children ?? [])) {
      const found = find(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function button(key: string): var {
    const row = find(installed, item => item.modelData?.compositeKey === key);
    return find(row, item => item.icon === Icon.bug && "hot" in item);
  }

  function hot(): var {
    return [plain, sourced].filter(key => button(key)?.hot);
  }

  function value(key: string): var {
    return Service.getPluginAPI(key)?.mainInstance?.value ?? null;
  }

  function state(): var {
    return {
      hot: hot(),
      watched: Object.keys(Service.pluginFileWatchers).sort(),
      values: [value(plain), value(sourced)]
    };
  }

  // The lit buttons and the watched copies have to agree.
  function reloads(keys: var): bool {
    const wanted = JSON.stringify(keys.slice().sort());
    return JSON.stringify(hot().sort()) === wanted && JSON.stringify(state().watched) === wanted;
  }

  function plan(): var {
    return [
          {
            name: "both copies run and neither is watched",
            until: () => button(plain)?.visible && button(sourced)?.visible && value(plain) === "plain" && value(sourced) === "sourced" && reloads([]),
            detail: state
          },
          {
            name: "the button of the sourced copy watches that copy",
            act: () => button(sourced).clicked(),
            until: () => reloads([sourced]),
            detail: state
          },
          {
            name: "an edit in its source reloads it and not the other copy",
            act: () => {
              plainGeneration = Service.lifecycleFor(plain).generation;
              Quickshell.execDetached(["cp", edited + "/Main.qml", edited + "/manifest.json", Quickshell.env("TWIN_FOLDER")]);
            },
            until: () => value(sourced) === "edited" && value(plain) === "plain" && Service.lifecycleFor(plain).generation === plainGeneration,
            detail: state
          },
          {
            name: "the button of the other copy adds only that copy",
            act: () => button(plain).clicked(),
            until: () => reloads([plain, sourced]),
            detail: state
          },
          {
            name: "each copy is switched off by itself",
            act: () => button(sourced).clicked(),
            until: () => reloads([plain]),
            detail: state
          }
        ];
  }
}
