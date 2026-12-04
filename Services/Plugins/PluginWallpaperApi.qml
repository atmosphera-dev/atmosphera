import QtQuick

// The host supplies the routes. A facade constructed without a writer cannot
// submit wallpaper changes, and never falls back to the native shell.
QtObject {
  id: root

  property var currentRoute: null
  property var snapshotRoute: null
  property var requestRoute: null

  signal changed(string screenName, string path)

  function current(screenName: string): string {
    return root.currentRoute?.(screenName) ?? "";
  }

  function snapshot(): var {
    return root.snapshotRoute?.() ?? ({});
  }

  function request(path: string, target, onSettled): void {
    let pending = typeof onSettled === "function";
    function settle(result) {
      if (!pending)
        return;
      pending = false;
      onSettled(result);
    }
    if (!root.requestRoute || root.requestRoute(path, target, settle) === false)
      Qt.callLater(settle, {
                     ok: false,
                     reason: "refused"
                   });
  }
}
