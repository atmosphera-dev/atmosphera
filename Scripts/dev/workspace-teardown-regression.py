#!/usr/bin/env python3
"""A Workspace widget that goes away with work queued stays quiet; one that lives refreshes.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/workspace-teardown-regression.py --workspace NEW_DISK_BACKED_DIR
Queues a refresh in a real bar and removes that bar in the same turn. The queued
call then runs in a widget without a context; any error it logs fails the run.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  property string living: ""
  property string leaving: ""
  property var focusChanges: []

  function widget(name) {
    return BarService.barTokenForScreen(name) !== 0 ? BarService.lookupWidget("Workspace", name) ?? null : null;
  }

  function focusedIn(item) {
    for (let i = 0; i < (item?.localWorkspaces.count ?? 0); i++) {
      if (item.localWorkspaces.get(i).isFocused)
        return item.localWorkspaces.get(i).id;
    }
    return null;
  }

  function filled(name) {
    return (widget(name)?.localWorkspaces.count ?? 0) > 0;
  }

  function removeBar(name) {
    Settings.data.bar.monitors = Quickshell.screens.map(screen => screen.name).filter(other => other !== name);
    return true;
  }
'''

STEPS = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      const names = Quickshell.screens.map(screen => screen.name);
      living = names.find(name => focusedIn(widget(name)) !== null) ?? "";
      leaving = names.find(name => name !== living);
      return living !== "" && filled(leaving);
    },
    () => {
      widget(leaving).scheduleRefresh();
      return removeBar(leaving);
    },
    () => widget(leaving) === null,
    () => {
      probeCheck("removed-with-a-refresh-queued", true);
      Settings.data.bar.monitors = [];
      return true;
    },
    () => filled(leaving),
    () => {
      widget(leaving).widgetSettings = {showApplications: true};
      return true;
    },
    () => widget(leaving).appVisible,
    () => {
      widget(leaving).windowRevision++;
      widget(leaving).scheduleRefresh();
      return removeBar(leaving);
    },
    () => widget(leaving) === null,
    () => {
      probeCheck("removed-with-grouped-work-queued", true);
      const item = widget(living);
      item.workspaceChanged.connect(id => focusChanges.push(id));
      item.lastFocusedWorkspaceId = "another one";
      item.localWorkspaces.clear();
      item.scheduleRefresh();
      return true;
    },
    () => filled(living),
    () => {
      const item = widget(living);
      const id = focusedIn(item);
      probeCheck("living-widget-refreshes", id !== null && item.lastFocusedWorkspaceId === id && focusChanges.join() === String(id), focusChanges);
      probeCheck("living-widget-plays-its-wave", item.effectsActive, item.masterProgress);
      return true;
    },
    () => !widget(living).effectsActive && widget(living).masterProgress === 0,
    () => {
      probeCheck("wave-ends", true);
      return true;
    }
'''

EXPECTED = ['removed-with-a-refresh-queued', 'removed-with-grouped-work-queued', 'living-widget-refreshes',
            'living-widget-plays-its-wave', 'wave-ends']

if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import qs.Services.UI\n'))
