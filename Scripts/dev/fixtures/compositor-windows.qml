// Private shell for compositor-windows-regression.py. Never imported by the
// production shell. Reports the real compositor service's grouped windows and
// acts on a grouped row exactly as a workspace icon does.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Services.Compositor

ShellRoot {
  id: root

  function groups() {
    const ids = [];
    for (let i = 0; i < CompositorService.windows.count; i++) {
      const id = CompositorService.windows.get(i).workspaceId;
      if (!ids.includes(id))
        ids.push(id);
    }
    return ids.map(id => ({
      workspaceId: id,
      windows: CompositorService.getWindowsForWorkspace(id)
    }));
  }

    function workspaceName(id) {
    for (let i = 0; i < CompositorService.workspaces.count; i++) {
    const row = CompositorService.workspaces.get(i);
    if (row.id === id)
    return row.name;
  }
    return null;
  }

    // Focusing a window needs a seat, which Quickshell takes from the last key or
    // click. A real icon was just clicked; here one key press stands in for that.
    PanelWindow {
    id: keyTarget
    property bool received: false
    implicitWidth: 1
    implicitHeight: 1
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.keyboardFocus: received ? WlrKeyboardFocus.None : WlrKeyboardFocus.Exclusive
    Item {
    focus: true
    Keys.onPressed: keyTarget.received = true
  }
  }

    IpcHandler {
    target: "windows"

    function gotKey(): string {
    return String(keyTarget.received);
  }

    function state(): string {
    return JSON.stringify(root.groups().map(group => ({
    workspace: root.workspaceName(group.workspaceId),
    titles: group.windows.map(window => window.title).sort()
  })));
  }

    function act(kind: string, title: string): string {
    for (const group of root.groups()) {
    const window = group.windows.find(window => window.title === title);
    if (!window)
    continue;
    if (kind === "focus")
    CompositorService.focusWindow(window);
    else
    CompositorService.closeWindow(window);
    return "sent";
  }
    return "no such window";
  }
  }
  }
