#!/usr/bin/env python3
"""A plugin can close what it opened on a screen that is only kept for that, and opens nothing new there.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/plugin-kept-panel-regression.py --workspace NEW_DISK_BACKED_DIR
Panels are kept to outputs with a bar. Each case opens a panel while no output has one,
then a bar comes to the other output, and the plugin asks without naming a screen.
"""
import json

from full_shell_probe import probe_arguments, run_probe
from plugin_core_probe import manifest, put_json

PLUGIN = 'kept-fixture'
PANEL = '''import QtQuick
Item {
  property var pluginApi: null
  readonly property real contentPreferredWidth: 240
  readonly property real contentPreferredHeight: 160
}
'''

MEMBERS = r'''
  property var current: null
  property var other: null
  property var api: null
  property var second: null
  property var offered: []

  function bar(screen) {
    return BarService.barTokenForScreen(screen.name) !== 0;
  }

  function hosted(screen) {
    return PanelService.hasPanel("pluginPanel1-" + screen.name);
  }

  // The outputs on which the plugin's own panel is open
  function own() {
    return Quickshell.screens.filter(screen => ["pluginPanel1", "pluginPanel2"].some(name => {
      const panel = PanelService.registeredPanels[name + "-" + screen.name];
      return panel?.currentPluginId === api.pluginId && panel.isPanelOpen && !panel.isClosing;
    })).map(screen => screen.name).join();
  }

  function shown(name) {
    return Quickshell.screens.filter(screen => {
      const panel = PanelService.registeredPanels[name + "-" + screen.name];
      return !!panel?.isPanelOpen && !panel.isClosing;
    }).map(screen => screen.name).join();
  }

  function noBar() {
    Settings.data.bar.monitors = ["GONE-1"];
    return true;
  }

  function barElsewhere() {
    Settings.data.bar.monitors = ["GONE-1", other.name];
    return true;
  }

  // The shell first finds out which screen is current, then acts.
  function answered() {
    return !Service.screenDetector.pendingRequest && !Service.shellRequestScreenDetector?.pendingRequest;
  }

  function mainLauncher(action) {
    return api.requestLauncher(({action: action}));
  }
'''

RESET = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      return noBar();
    },
    () => hosted(current) && !bar(other),'''

STEPS = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      Settings.data.appLauncher.overviewLayer = false;
      Service.screenDetector.withCurrentScreen(screen => current = screen, true);
      return true;
    },
    () => current !== null,
    () => {
      other = Quickshell.screens.find(screen => screen !== current);
      api = Service.getPluginAPI("PLUGIN");
      return !!api && Service.canPresentPlugin("PLUGIN");
    },
RESET
    () => api.openPanel(current),
    () => own() === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => {
      probeCheck("own-panel-is-kept", own() === current.name && hosted(current), own());
      api.closePanel();
      return true;
    },
    answered,
    () => {
      probeCheck("own-panel-closes", own() === "", own());
      return true;
    },
    () => {
      PanelService.openedPanel?.closeImmediately();
      return true;
    },
    () => !hosted(current),
    () => {
      api.togglePanel();
      return true;
    },
    () => own() !== "",
    () => {
      probeCheck("own-panel-opens-beside-the-bar", own() === other.name, own());
      return true;
    },
RESET
    () => api.openPanel(current),
    () => own() === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => {
      api.togglePanel();
      return true;
    },
    answered,
    () => {
      probeCheck("toggle-closes-own-panel", own() === "", own());
      return true;
    },
RESET
    () => PanelService.requestShellPanel(current, "battery", "toggle", null),
    () => PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => {
      probeCheck("shell-panel-is-seen-open", PanelService.isShellPanelOpen(current, "battery"), shown("batteryPanel"));
      probeCheck("another-shell-panel-is-refused", !PanelService.requestShellPanel(current, "sessionMenu", "open", null) && shown("sessionMenuPanel") === "", shown("sessionMenuPanel"));
      probeCheck("shell-panel-closes", PanelService.requestShellPanel(current, "battery", "toggle", null) && shown("batteryPanel") === "", shown("batteryPanel"));
      probeCheck("shell-panel-stays-closed", !PanelService.requestShellPanel(current, "battery", "toggle", null) && shown("batteryPanel") === "", shown("batteryPanel"));
      return true;
    },
RESET
    () => mainLauncher("open"),
    () => shown("launcherPanel") === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => mainLauncher("close") || true,
    answered,
    () => {
      probeCheck("launcher-closes", shown("launcherPanel") === "", shown("launcherPanel"));
      return true;
    },
RESET
    () => mainLauncher("open"),
    () => shown("launcherPanel") === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => mainLauncher("open"),
    answered,
    () => {
      probeCheck("launcher-opens-beside-the-bar", shown("launcherPanel") === other.name, shown("launcherPanel"));
      return true;
    },
RESET
    // Any other request goes past a screen that only keeps the launcher.
    () => mainLauncher("open"),
    () => shown("launcherPanel") === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => Service.dispatchMainShellRequest(api, screen => offered.push(screen.name) > 0, null),
    answered,
    () => {
      probeCheck("another-request-skips-the-kept-screen", offered.join() === other.name && shown("launcherPanel") === current.name, offered);
      return true;
    },
RESET
    // Another instance becomes the current one while the shell looks for the screen.
    () => {
      Settings.data.bar.widgets.right = [{id: "plugin:PLUGIN"}];
      return true;
    },
    () => {
      second = PluginInstances.apiFor("PLUGIN", {kind: "bar", list: "global", section: "right", index: 0});
      return !!second && PluginInstances.ownsInvocationApi(api, second);
    },
    () => api.openPanel(current),
    () => own() === current.name && PanelService.openedPanel?.isPanelVisible && barElsewhere(),
    () => bar(other),
    () => {
      const first = PluginInstances.latestInvocationApi(api);
      api.togglePanel();
      const waits = !answered();
      PluginInstances.noteSpawnedView(second);
      probeCheck("another-instance-takes-over", waits && first !== second && PluginInstances.latestInvocationApi(api) === second);
      return true;
    },
    answered,
    () => {
      probeCheck("toggle-acts-for-the-instance-it-looked-at", own() === other.name, own());
      return true;
    }
'''.replace('PLUGIN', PLUGIN).replace('RESET', RESET.strip('\n'))

EXPECTED = ['own-panel-is-kept', 'own-panel-closes', 'own-panel-opens-beside-the-bar', 'toggle-closes-own-panel',
            'shell-panel-is-seen-open', 'another-shell-panel-is-refused', 'shell-panel-closes', 'shell-panel-stays-closed',
            'launcher-closes', 'launcher-opens-beside-the-bar', 'another-request-skips-the-kept-screen',
            'another-instance-takes-over', 'toggle-acts-for-the-instance-it-looked-at']


def install(config):
    """Put an enabled plugin with a panel into the new profile."""
    plugin = config / 'plugins' / PLUGIN / '1.0.0'
    manifest(plugin, PLUGIN, '1.0.0')
    info = json.loads((plugin / 'manifest.json').read_text())
    info['entryPoints']['panel'] = 'Panel.qml'
    put_json(plugin / 'manifest.json', info)
    (plugin / 'Panel.qml').write_text(PANEL)
    put_json(plugin.parent / '.versions.json', dict(active='1.0.0', previous=None))
    put_json(config / 'plugins.json', dict(version=6, sources=[], states={PLUGIN: dict(enabled=True)}))


if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import qs.Services.Plugins\nimport qs.Services.UI\n', profile=install))
