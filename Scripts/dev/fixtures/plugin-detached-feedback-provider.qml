import QtQuick
import Quickshell

Item {
  id: root
  required property var pluginApi
  property var launcher: null
  readonly property string supportedLayouts: "list"
  property var admission: null

  function handleCommand(query): bool {
    return query === ">m4b";
  }

  function getResults(query): var {
    return [
          {
            name: "M4b deferred result",
            icon: "copy",
            isTablerIcon: true,
            provider: root,
            onActivate: root.activate
          }
        ];
  }

  function getItemActions(row): var {
    return [
          {
            icon: "copy",
            tooltip: "M4b row action",
            action: root.rowAction
          }
        ];
  }

  function activate(host): void {
    admit(host, "activate");
  }

  function rowAction(host): void {
    admit(host, "row");
  }

  function admit(host, path): void {
    const receipt = host?.deferToast?.() ?? null;
    admission = {
      host,
      path,
      receipt,
      same: !!receipt && receipt === host.deferToast(),
      frozen: !!receipt && Object.isFrozen(receipt),
      issued: Date.now()
    };
    launcher.close();
  }

  function releaseClipboard(token: string): void {
    Quickshell.execDetached(["wl-copy", "--", token]);
  }
}
