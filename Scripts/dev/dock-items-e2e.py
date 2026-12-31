#!/usr/bin/env python3
"""The dock's items changed from everywhere else, on the guest's niri session. Run only in the assigned VM.

The launcher and the settings page of a copy of the shell are used with a real pointer. Each change has
to show in the dock, and to be there after a restart.
"""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

_spec = importlib.util.spec_from_file_location('dock_pointer', Path(__file__).with_name('dock-pointer-regression.py'))
dock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dock)
APPS, wait_for = dock.APPS, dock.wait_for

PROBE = r'''
  // What can be seen in a panel, or in a list open in it, by its tooltip or text:
  // [name, x, y, enabled] with the middle of each on the screen.
  function testShown(item, found) {
    if (!item?.visible || item.opacity === 0)
      return found;
    const name = item.tooltipText || item.text;
    if (name && typeof name === "string") {
      const at = item.mapToItem(null, item.width / 2, item.height / 2);
      found.push([name, at.x, at.y, item.enabled]);
    }
    if (item.popup?.visible)
      testShown(item.popup.contentItem, found);
    Array.from(item.children).forEach(child => testShown(child, found));
    return found;
  }
  property var testWatchedButton: null
  IpcHandler {
    target: "itemsTest"
    function shown(panel: string): string {
      const found = PanelService.getPanel(panel, root.modelData, false);
      return JSON.stringify(found?.isPanelOpen ? testShown(found, []) : []);
    }
    // Still true while it fades out
    function isOpen(panel: string): bool {
      return PanelService.getPanel(panel, root.modelData, false)?.isPanelOpen ?? false;
    }
    // Keep an eye on a button of the launcher, and tell whether it is still that one
    function watch(name: string) {
      root.testWatchedButton = root.testFind(PanelService.getPanel("launcherPanel", root.modelData, false).launcherCoreRef, item => item.tooltipText === name && item.clicked !== undefined);
    }
    function watched(): string {
      return root.testWatchedButton?.tooltipText ?? "";
    }
    function refresh() {
      PanelService.getPanel("launcherPanel", root.modelData, false).launcherCoreRef.updateResults();
    }
    function search(text: string) {
      PanelService.setLauncherSearchText(root.modelData, text);
    }
    // What typing into the open list of apps does
    function filter(text: string) {
      root.testFind(PanelService.getPanel("settingsPanel", root.modelData, false), item => item.without !== undefined).searchText = text;
    }
    function launcherPins(): string {
      return JSON.stringify(Array.from(Settings.data.appLauncher.pinnedApps));
    }
  }
'''


def call(session, target, method, *values):
    return subprocess.run(['qs', 'ipc', '--pid', str(session.process.pid), 'call', target, method, *values],
                          text=True, capture_output=True, timeout=30, check=True).stdout.strip()


def shown(session, panel, name):
    """Where the enabled things with this name are, from top to bottom."""
    found = json.loads(call(session, 'itemsTest', 'shown', panel))
    return sorted(((x, y) for text, x, y, enabled in found if text == name and enabled), key=lambda place: place[1])


def press(session, panel, name, number=0):
    """Click one of them, once they have stopped moving."""
    seen = [None]

    def same():
        now = shown(session, panel, name)
        known, seen[0] = seen[0] == now, now
        return known and len(now) > number and now
    session.click(*wait_for(same, f'{name} in the {panel}')[number])


def order(session):
    """What the dock shows, by name: apps, separators and nothing else."""
    state = session.state()
    return [icon['app'] for icon in state['view']['icons']] if state['view'] else []


def has(session, items):
    wait_for(lambda: session.state()['pins'] == items and order(session) == items, f'the dock with {items}, not {order(session)}')


def from_the_launcher(session, view):
    """An app that doesn't run gets into the dock and out of it. The launcher's own pin is another thing."""
    kept = [APPS[0], 'separator:1']
    session.configure(pinnedApps=kept)
    session.ipc('configure', json.dumps(dict(appLauncher=dict(viewMode=view))))
    call(session, 'launcher', 'toggle')
    wait_for(lambda: shown(session, 'launcherPanel', 'Dock Test 0'), 'the launcher')
    call(session, 'itemsTest', 'search', 'Dock Test 3')
    # The first app of the whole list has the same buttons in the same place
    wait_for(lambda: shown(session, 'launcherPanel', 'Dock Test 3') and not shown(session, 'launcherPanel', 'Dock Test 0'), 'the app that was searched for')
    # A new button takes no press until it is laid out, so refreshed results have to leave this one
    wait_for(lambda: shown(session, 'launcherPanel', 'Keep in Dock'), 'the action')
    call(session, 'itemsTest', 'watch', 'Keep in Dock')
    call(session, 'itemsTest', 'refresh')
    assert call(session, 'itemsTest', 'watched') == 'Keep in Dock', 'refreshed results replaced the button'
    press(session, 'launcherPanel', 'Keep in Dock')
    has(session, kept + [APPS[3]])
    assert call(session, 'itemsTest', 'watched') == 'Remove from Dock', 'the button is another one after its action'
    assert call(session, 'itemsTest', 'launcherPins') == '[]', 'pinned in the launcher as well'
    press(session, 'launcherPanel', 'Pin')
    wait_for(lambda: json.loads(call(session, 'itemsTest', 'launcherPins')) == [APPS[3]], 'the pin of the launcher')
    press(session, 'launcherPanel', 'Remove from Dock')
    has(session, kept)
    assert json.loads(call(session, 'itemsTest', 'launcherPins')) == [APPS[3]], 'unpinned in the launcher as well'
    press(session, 'launcherPanel', 'Unpin')
    wait_for(lambda: call(session, 'itemsTest', 'launcherPins') == '[]', 'the launcher without the pin')
    assert session.starts() == [], session.starts()
    call(session, 'launcher', 'toggle')
    wait_for(lambda: call(session, 'itemsTest', 'isOpen', 'launcherPanel') == 'false', 'the launcher closing')


def from_the_settings(session):
    """Its page adds, moves and removes, and the dock follows at once."""
    session.configure(pinnedApps=[APPS[0]])
    call(session, 'settings', 'openTab', 'dock/2')
    press(session, 'settingsPanel', 'Choose an app...')
    wait_for(lambda: shown(session, 'settingsPanel', 'Dock Test 2'), 'the list of apps')
    call(session, 'itemsTest', 'filter', 'Dock Test 1')
    # The search field above it has that text as well
    press(session, 'settingsPanel', 'Dock Test 1', -1)
    has(session, [APPS[0], APPS[1]])
    press(session, 'settingsPanel', 'Add separator')
    has(session, [APPS[0], APPS[1], 'separator:1'])
    # The first item has nothing above it, so these are the second's and the third's
    press(session, 'settingsPanel', 'Move up', 1)
    has(session, [APPS[0], 'separator:1', APPS[1]])
    press(session, 'settingsPanel', 'Move down')
    has(session, ['separator:1', APPS[0], APPS[1]])
    press(session, 'settingsPanel', 'Remove from Dock', 1)
    has(session, ['separator:1', APPS[0]])
    press(session, 'settingsPanel', 'Remove separator')
    has(session, [APPS[0]])
    session.ipc('closeSettings')
    session.until(lambda now: not now['settings'], 'the settings page closing')


def inside(shell, work):
    session = dock.Session(shell, work)
    try:
        for view in ('list', 'grid'):
            from_the_launcher(session, view)
            session.passed(f'the {view} of the launcher keeps an app in the dock and removes it, beside its own pin')
        from_the_settings(session)
        session.passed('the settings page adds, moves and removes items')
        items = [APPS[2], 'separator:2', APPS[0], 'separator:1']
        session.configure(pinnedApps=items)
        wait_for(lambda: session.stored('pinnedApps') == items, 'the items being stored')
        session.stop()
        session = dock.Session(shell, work)
        has(session, items)
        session.passed('they are there after a restart, in their order')
        print('DOCK_ITEMS: PASS', flush=True)
    except AssertionError:
        session.keep_evidence()
        raise
    finally:
        session.stop()


if __name__ == '__main__':
    sys.exit(dock.main(__doc__, Path(__file__), inside, 'DOCK_ITEMS', PROBE))
