#!/usr/bin/env python3
"""IPC requests survive unknown names, missing panels and missing screens.

Run only inside an assigned Wayland test VM:
  python3 -B Scripts/dev/ipc-screen-requests-regression.py --workspace NEW_DISK_BACKED_DIR
Names and panels go through real `qs ipc` calls to a private shell. Screens come
and go in a copy of CurrentScreenDetector whose screen list and detection window
the probe controls; the rest of that file runs as written.
"""
import re

from full_shell_probe import probe_arguments, run_probe

DETECTOR = 'Services/Control/CurrentScreenDetector.qml'

MEMBERS = r'''
  property bool ipcDone: true
  property var ipcResults: []
  property var savedPanels: null
  readonly property var screenA: ({name: "A", x: 0, y: 0})
  readonly property var screenB: ({name: "B", x: 100, y: 0})

  Process {
    id: ipcCall
    onExited: shellRoot.ipcDone = true
  }

  ProbeScreenDetector { id: probeDetector }

  function ipcRun(target, method, ...values) {
    ipcDone = false;
    ipcCall.command = ["qs", "-p", Quickshell.shellDir, "ipc", "call", target, method, ...values];
    ipcCall.running = true;
    return true;
  }

  // The call returned and the shell finished looking for a screen.
  function ipcSettled() {
    return ipcDone && !IPCService.screenDetector.pendingRequest;
  }

  // The panel a call opened, on whichever output the shell chose.
  function ipcOpened(name) {
    const panel = PanelService.openedPanel;
    return ipcSettled() && panel?.isPanelVisible && panel.objectName.startsWith(name + "-") ? panel : null;
  }

  function ipcWithout(panels, prefix) {
    const rest = {};
    for (const name in panels) {
      if (!name.startsWith(prefix))
        rest[name] = panels[name];
    }
    return rest;
  }

  function screenRequest(label, skipBarCheck) {
    probeDetector.withCurrentScreen(screen => ipcResults.push({label, screen}), skipBarCheck ?? true,
                                    () => ipcResults.push({label, screen: null}));
  }

  function screenCheck(name, expected) {
    const actual = ipcResults.map(result => result.label + ":" + (result.screen?.name ?? "failed")).join(",");
    probeCheck(name, actual === expected, actual);
    ipcResults = [];
    return true;
  }

  function screensReset(screens) {
    ipcResults = [];
    Settings.data.bar.monitors = [];
    probeDetector.probeScreens = screens;
    return true;
  }
'''

STEPS = r'''
    () => {
      if (PanelService.openedPanel)
        PanelService.openedPanel.closeImmediately();
      Settings.data.ui.settingsPanelMode = "centered";
      const general = SettingsPanel.Tab.General;
      const tabs = ["constructor", "valueOf", "__proto__", "nonsense", ""].map(name => IPCService._resolveSettingsTab(name));
      probeCheck("unknown-tabs-are-general", tabs.every(tab => tab === general), tabs.map(String));
      const known = IPCService._parseSettingsTabArg("Color-Scheme/2");
      probeCheck("known-tab-and-subtab", known.tab === SettingsPanel.Tab.ColorScheme && known.subTab === 2, known);
      return ipcRun("settings", "openTab", "audio");
    },
    () => ipcOpened("settingsPanel") !== null,
    () => {
      const panel = ipcOpened("settingsPanel");
      probeCheck("known-tab-opens", panel.requestedTab === SettingsPanel.Tab.Audio, panel.requestedTab);
      panel.closeImmediately();
      return ipcRun("settings", "openTab", "constructor");
    },
    () => ipcOpened("settingsPanel") !== null,
    () => {
      const panel = ipcOpened("settingsPanel");
      probeCheck("inherited-name-opens-general", panel.requestedTab === SettingsPanel.Tab.General, panel.requestedTab);
      panel.closeImmediately();
      savedPanels = PanelService.registeredPanels;
      PanelService.registeredPanels = ipcWithout(savedPanels, "notificationHistoryPanel-");
      return ipcRun("notifications", "toggleHistory");
    },
    () => ipcSettled(),
    () => {
      probeCheck("absent-history-stays-absent", PanelService.openedPanel === null, PanelService.openedPanel?.objectName);
      probeCheck("absent-history-is-refused", IPCService._toggleNotificationHistory(Quickshell.screens[0]) === false);
      PanelService.registeredPanels = savedPanels;
      probeCheck("history-needs-a-screen", IPCService._toggleNotificationHistory(null) === false && PanelService.openedPanel === null);
      return ipcRun("notifications", "toggleHistory");
    },
    () => ipcOpened("notificationHistoryPanel") !== null,
    () => {
      ipcOpened("notificationHistoryPanel").closeImmediately();
      probeCheck("present-history-opens", true);
      const wallpaper = WallpaperService.getWallpaper(Quickshell.screens[0].name) ?? "";
      probeCheck("wallpaper-query-without-screens", IPCService._firstScreenWallpaper([]) === "" && IPCService._firstScreenWallpaper(Quickshell.screens) === wallpaper);
      return screensReset([]);
    },
    // No screen at all: the request fails and the next one is served.
    () => {
      screenRequest("first");
      screenCheck("no-screen-fails-the-request", "first:failed");
      probeDetector.probeScreens = [screenA];
      screenRequest("second");
      return screenCheck("request-after-no-screen", "second:A");
    },
    // A plugin's request ends too: it is offered the shell's own fallback output.
    () => screensReset([]),
    () => {
      const shellDetector = Service.shellRequestScreenDetector;
      const offered = [];
      Service.shellRequestScreenDetector = probeDetector;
      const accepted = Service.dispatchMainShellRequest({_feedbackCurrent: () => true}, screen => offered.push(screen.name) > 0);
      Service.shellRequestScreenDetector = shellDetector;
      const fallback = PanelService.findScreenForPanels().name;
      probeCheck("plugin-request-without-a-screen-ends", accepted && offered.join() === fallback && Service._pendingShellRequest === null, offered);
      return true;
    },
    // Screens vanish while the detection window is up.
    () => screensReset([screenA, screenB]),
    () => {
      screenRequest("pending");
      screenRequest("ignored");
      probeDetector.probeWindow.screen = {name: "A"};
      probeDetector.probeScreens = [];
      screenCheck("losing-all-screens-fails-the-request", "pending:failed");
      probeDetector.probeScreens = [screenB];
      screenRequest("later");
      return screenCheck("request-after-losing-all-screens", "later:B");
    },
    // One of two screens vanishes; the request uses the one that is left.
    () => screensReset([screenA, screenB]),
    () => {
      screenRequest("unplugged");
      probeDetector.probeWindow.screen = {name: "B"};
      probeDetector.probeScreens = [screenA];
      return true;
    },
    () => ipcResults.length > 0 && screenCheck("losing-one-screen-uses-another", "unplugged:A"),
    () => screensReset([screenA, screenB]),
    () => {
      screenRequest("detected");
      probeDetector.probeWindow.screen = {name: "B"};
      return true;
    },
    () => ipcResults.length > 0,
    () => {
      probeCheck("detected-screen-is-the-connected-one", ipcResults[0].screen === screenB);
      return screenCheck("detection-finds-the-screen", "detected:B");
    },
    () => screensReset([screenA, screenB]),
    () => {
      screenRequest("window-lost");
      probeDetector.probeWindow.screen = {name: "B"};
      probeDetector.probeWindow.screen = null;
      return true;
    },
    () => ipcResults.length > 0 && screenCheck("lost-detection-uses-primary", "window-lost:A"),
    // A screen without a bar is replaced unless the caller skips the check.
    () => screensReset([screenA, screenB]),
    () => {
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      Settings.data.bar.monitors = ["A"];
      probeDetector.probeFocused = screenB;
      screenRequest("bar", false);
      screenRequest("any", true);
      probeDetector.probeFocused = null;
      return screenCheck("bar-check-is-kept", "bar:A,any:B");
    },
    // Without a bar on any connected screen there is nothing to replace it with.
    () => {
      probeDetector.probeFocused = screenB;
      Settings.data.bar.monitors = ["<none>"];
      screenRequest("none", false);
      Settings.data.bar.monitors = ["GONE"];
      screenRequest("gone", false);
      Settings.data.bar.monitors = ["A"];
      screenRequest("back", false);
      probeDetector.probeScreens = [screenB];
      screenRequest("unplugged", false);
      probeDetector.probeFocused = null;
      return screenCheck("no-bar-anywhere-keeps-the-screen", "none:B,gone:B,back:A,unplugged:B");
    },
    // A callback that throws does not block the next request.
    () => screensReset([screenA, screenB]),
    () => {
      probeDetector.withCurrentScreen(screen => { throw new Error("probe callback"); }, true);
      probeDetector.probeWindow.screen = {name: "A"};
      return true;
    },
    () => probeDetector.probeWindow === null,
    () => {
      screenRequest("after-throw");
      probeDetector.probeWindow.screen = {name: "B"};
      return true;
    },
    () => ipcResults.length > 0 && screenCheck("request-after-a-failed-callback", "after-throw:B")
'''

EXPECTED = ['unknown-tabs-are-general', 'known-tab-and-subtab', 'known-tab-opens', 'inherited-name-opens-general',
            'absent-history-stays-absent', 'absent-history-is-refused', 'history-needs-a-screen',
            'present-history-opens', 'wallpaper-query-without-screens', 'no-screen-fails-the-request',
            'request-after-no-screen', 'plugin-request-without-a-screen-ends', 'losing-all-screens-fails-the-request',
            'request-after-losing-all-screens',
            'losing-one-screen-uses-another', 'detected-screen-is-the-connected-one', 'detection-finds-the-screen',
            'lost-detection-uses-primary', 'bar-check-is-kept', 'no-bar-anywhere-keeps-the-screen',
            'request-after-a-failed-callback']


def controlled_detector(source):
    """Give the detector a scripted screen list, focus and detection window."""
    source, windows = re.subn(r'sourceComponent: PanelWindow \{.*?onScreenChanged: root\.screenDetected\(screen\)\s*\}',
                              'sourceComponent: Item {\n'
                              '      property var screen: null\n'
                              '      Component.onCompleted: root.probeWindow = this\n'
                              '      Component.onDestruction: root.probeWindow = null\n'
                              '      onScreenChanged: root.screenDetected(screen)\n'
                              '    }', source, flags=re.S)
    source, roots = re.subn(r'(\n  id: root\n)', r'\1  property var probeScreens: []\n'
                            '  property var probeFocused: null\n  property var probeWindow: null\n', source)
    if (windows, roots) != (1, 1):
        raise ValueError(f'unexpected detector source: {windows} windows, {roots} roots')
    source = source.replace('Quickshell.screens', 'root.probeScreens')
    source = source.replace('CompositorService.getFocusedScreen()', 'root.probeFocused')
    return source.replace('target: Quickshell\n    function onScreensChanged', 'target: root\n    function onProbeScreensChanged')


def add_detector(shell):
    text = controlled_detector((shell / DETECTOR).read_text())
    (shell / DETECTOR).with_name('ProbeScreenDetector.qml').write_text(text)


if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import Quickshell.Io\nimport qs.Services.UI\n', edit=add_detector))
