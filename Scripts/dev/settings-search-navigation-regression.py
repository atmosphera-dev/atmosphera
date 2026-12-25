#!/usr/bin/env python3
"""Open launcher Settings results in the real Settings content, in the guest.

Runs the full tree on the guest's Wayland display with a private profile, once as
a niri session and once without a known compositor, where the Compositor tab is hidden.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[2]
SESSION = ('NIRI_SOCKET', 'HYPRLAND_INSTANCE_SIGNATURE', 'SWAYSOCK', 'LABWC_PID', 'XDG_CURRENT_DESKTOP',
           'WAYLAND_DISPLAY', 'DISPLAY', 'ATMOSPHERA_CONFIG_DIR', 'ATMOSPHERA_SETTINGS_FILE',
           'ATMOSPHERA_CACHE_DIR', 'ATMOSPHERA_STATE_DIR')

SHELL = '''//@ pragma ShellId app.atmosphera.SearchNavigationTest
import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  SettingsBootstrap { id: bootstrap }
  Loader {
    active: bootstrap.ready
    sourceComponent: Component { SearchNavigationProbe {} }
  }
}
'''

PROBE = '''import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Launcher.Providers
import "Modules/Panels/Launcher/Helpers/LauncherSelection.js" as LauncherSelection
import qs.Modules.Panels.Settings
import qs.Services.Compositor
import qs.Services.UI

Item {
  id: root
  readonly property bool niri: Quickshell.env("EXPECT_NIRI") === "yes"

  SettingsProvider { id: provider }
  SettingsContent { id: content }

  // Stands in for the window: same calls as SettingsPanelWindow.navigateToEntry.
  QtObject {
    id: receiver
    property bool visible: false
    function navigateToEntry(entry) {
      content.requestedTab = entry.tab;
      content.initialize();
      root.verify(content.navigateToResult(entry));
    }
  }

  function check(condition, message) {
    if (!condition)
      throw new Error(message);
  }

  function results(labelKey) {
    return provider.getResults(">settings").filter(item => item.name === I18n.tr(labelKey));
  }

  // Six pages have a setting called "Position". Each result opens its own page.
  function checkPositions() {
    // The session menu has a position only without large buttons.
    Settings.data.sessionMenu.largeButtonsStyle = false;
    const tabs = [SettingsPanel.Tab.ControlCenter, SettingsPanel.Tab.Launcher, SettingsPanel.Tab.Notifications,
                  SettingsPanel.Tab.OSD, SettingsPanel.Tab.SessionMenu, SettingsPanel.Tab.Wallpaper];
    const places = results("common.position").map(item => item.description);
    content.searchText = I18n.tr("common.position");
    const entries = content.searchResults.filter(entry => entry.labelKey === "common.position");
    check(tabs.every(tab => entries.filter(entry => entry.tab === tab).length === 1) && entries.length === tabs.length,
          "Position results for tabs " + entries.map(entry => entry.tab));
    for (const entry of entries) {
      check(places.includes(I18n.tr(entry.tabLabel) + " \u203a " + I18n.tr(entry.subTabLabel)), "launcher misses Position in tab " + entry.tab);
      check(content.navigateToResult(entry) === true && currentTab() === entry.tab, "Position result opened tab " + currentTab());
      check(content.currentSubTabBar.currentIndex === entry.subTab, "Position result opened subtab " + content.currentSubTabBar.currentIndex);
    }
  }

  // A refresh gives the launcher new rows. The selection stays on its own setting.
  function checkSelection(query) {
    const rows = provider.getResults(query).filter(row => row.name === I18n.tr("common.position"));
    check(rows.length >= 6, "only " + rows.length + " rows named Position");
    for (const row of rows) {
      const refreshed = provider.getResults(query);
      const kept = refreshed[LauncherSelection.afterRefresh(refreshed, row, 0, false)];
      check(kept.name === row.name && kept.description === row.description, row.description + " lost its selection to " + kept.description);
    }
  }

  function currentTab() {
    return content.tabsModel[content.currentTabIndex].id;
  }

  function start() {
    check(CompositorService.isNiri === root.niri, "fixture compositor");
    Settings.data.ui.settingsPanelMode = "window";
    SettingsPanelService.settingsWindow = receiver;
    check(results("panels.compositor.folders-label").length === (root.niri ? 1 : 0), "launcher offers the hidden Compositor tab");
    const wifi = results("common.wifi");
    check(wifi.length === 1, "one launcher Wi-Fi result");
    wifi[0].onActivate();
  }

  function verify(opened) {
    run(function () {
      check(opened === true, "Wi-Fi result did not open");
      check(currentTab() === SettingsPanel.Tab.Connections, "Wi-Fi result opened tab " + currentTab());

      const compositor = SettingsSearchService.searchIndex.find(entry => entry.labelKey === "panels.compositor.folders-label");
      check(content.navigateToResult(compositor) === root.niri, "stale Compositor result admission");
      check(currentTab() === (root.niri ? SettingsPanel.Tab.Compositor : SettingsPanel.Tab.Connections), "stale Compositor result opened tab " + currentTab());

      content.searchText = I18n.tr("panels.compositor.folders-label");
      const offered = content.searchResults.some(entry => entry.labelKey === "panels.compositor.folders-label");
      check(offered === root.niri, "Settings search offers the hidden Compositor tab");
      content.searchText = I18n.tr("common.wifi");
      const local = content.searchResults.find(entry => entry.labelKey === "common.wifi");
      check(!!local && content.navigateToResult(local) === true, "Settings search opens Wi-Fi");
      check(currentTab() === SettingsPanel.Tab.Connections, "Settings search opened tab " + currentTab());
      checkPositions();
      checkSelection(">settings");
      checkSelection(">settings " + I18n.tr("common.position"));
      console.info("SETTINGS_SEARCH_NAVIGATION: PASS");
      Qt.exit(0);
    });
  }

  function run(step) {
    try {
      step();
    } catch (error) {
      console.error("SETTINGS_SEARCH_NAVIGATION: FAIL " + error);
      Qt.exit(1);
    }
  }

  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: {
      if (!Settings.isLoaded || !I18n.isLoaded || SettingsSearchService.searchIndex.length === 0)
        return;
      stop();
      root.run(root.start);
    }
  }
}
'''


class SearchNavigationTest(unittest.TestCase):
    def open_result(self, niri):
        with tempfile.TemporaryDirectory(prefix='sn-') as location:
            root = Path(location)
            tree = root / 'tree'
            shutil.copytree(SOURCE, tree, symlinks=True, ignore=shutil.ignore_patterns('.git', '.envrc', '__pycache__'))
            (tree / 'shell.qml').write_text(SHELL)
            (tree / 'SearchNavigationProbe.qml').write_text(PROBE)
            env = {key: value for key, value in os.environ.items() if key not in SESSION}
            display = Path(os.environ['XDG_RUNTIME_DIR']) / os.environ['WAYLAND_DISPLAY']
            env.update(QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software', WAYLAND_DISPLAY=str(display),
                       HOME=str(root), EXPECT_NIRI='yes' if niri else 'no')
            # The runtime directory is short because it holds sockets.
            for name, directory in (('CONFIG_HOME', 'config'), ('CACHE_HOME', 'cache'), ('DATA_HOME', 'data'),
                                    ('STATE_HOME', 'state'), ('RUNTIME_DIR', 'r')):
                path = root / directory
                path.mkdir(mode=0o700)
                env[f'XDG_{name}'] = str(path)
            if niri:
                env['NIRI_SOCKET'] = str(root / 'niri.sock')
            result = subprocess.run(['dbus-run-session', '--', 'timeout', '--kill-after=2', '60',
                                     'qs', '-p', str(tree), '--no-color'],
                                    capture_output=True, text=True, timeout=70, env=env)
            log = result.stdout + result.stderr
            self.assertIn('SETTINGS_SEARCH_NAVIGATION: PASS', log, log[-6000:])
            self.assertEqual(result.returncode, 0, log[-6000:])

    def test_results_open_their_tab_on_niri(self):
        self.open_result(True)

    def test_results_open_their_tab_elsewhere(self):
        self.open_result(False)


class SearchIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('search_index', SOURCE / 'Scripts/dev/build-settings-search-index.py')
        cls.index = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.index)

    CONTENT = '''
  Component {
    id: firstTab
    FirstTab {}
  }
  Component {
    id: secondTab
    SecondTab {}
  }
  function updateTabsModel() {
    let newTabs = [
          {
            "id": SettingsPanel.Tab.Second,
            "label": "second.title",
            "source": secondTab,
            "available": %s
          },
          {
            "id": SettingsPanel.Tab.First,
            "label": "first.title",
            "source": firstTab
          }
        ];
  }
'''

    def test_entries_use_the_tab_enum_not_the_position(self):
        tab_ids = self.index.parse_tab_ids('  enum Tab {\n    First,\n    Other,\n    Second\n  }\n')
        self.assertEqual(tab_ids, {'First': 0, 'Other': 1, 'Second': 2})
        self.assertEqual(self.index.build_tab_mappings(self.CONTENT % 'CompositorService.isNiri', tab_ids), (
            {'SecondTab': 2, 'FirstTab': 0}, {'SecondTab': 'second.title', 'FirstTab': 'first.title'},
            {2: 'CompositorService.isNiri'}))

    def test_a_label_is_kept_once_per_page(self):
        def entry(tab, sub_tab, label, widget='NToggle'):
            return {'tab': tab, 'subTab': sub_tab, 'labelKey': label, 'widget': widget}
        first = entry(1, 0, 'common.position')
        others = [entry(2, 0, 'common.position'), entry(1, 1, 'common.position'), entry(1, None, 'common.position'),
                  entry(1, 0, 'common.size')]
        repeated = entry(1, 0, 'common.position', 'NComboBox')
        self.assertEqual(self.index.unique_entries([first, *others, repeated]), [first, *others])
        self.assertEqual(self.index.unique_entries([]), [])

    def test_the_shipped_index_has_every_control(self):
        settings = SOURCE / 'Modules/Panels/Settings'
        mappings = self.index.build_tab_mappings((settings / 'SettingsContent.qml').read_text(),
                                                 self.index.parse_tab_ids((settings / 'SettingsPanel.qml').read_text()))

        def places(entries):
            return {(entry['tab'], entry['subTab'], entry['labelKey']) for entry in entries}
        shipped = json.loads((SOURCE / 'Assets/settings-search-index.json').read_text())
        in_source = [entry for path in sorted((settings / 'Tabs').rglob('*.qml'))
                     for entry in self.index.extract_entries(path, *mappings)]
        self.assertGreater(len(in_source), 300)
        self.assertEqual(places(in_source) - places(shipped), set())
        self.assertEqual(len(places(shipped)), len(shipped))

    def test_unreadable_tabs_are_refused(self):
        with self.assertRaises(ValueError):
            self.index.parse_tab_ids('enum Tab { First = 4 }')
        with self.assertRaises(ValueError):
            self.index.parse_tabs_model(self.CONTENT % 'root.somethingLocal')

    def test_settings_in_a_conditional_tab_inherit_its_condition(self):
        with tempfile.TemporaryDirectory(prefix='si-') as location:
            tabs = Path(location)
            (tabs / 'SecondTab.qml').write_text(
                'Item {\n  NToggle {\n    label: I18n.tr("second.toggle")\n    visible: Settings.data.ui.shown\n  }\n}\n')
            original, self.index.TABS_DIR = self.index.TABS_DIR, tabs
            try:
                entry, = self.index.extract_entries(tabs / 'SecondTab.qml', {'SecondTab': 2}, {'SecondTab': 'second.title'},
                                                    {2: 'CompositorService.isNiri'})
            finally:
                self.index.TABS_DIR = original
        self.assertEqual(entry['tab'], 2)
        self.assertEqual(entry['visibleWhen'], ['CompositorService.isNiri', 'Settings.data.ui.shown'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
