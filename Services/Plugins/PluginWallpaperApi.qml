import QtQuick

// The host supplies the routes. A facade constructed without a writer cannot
// submit wallpaper changes, and never falls back to the native shell.
QtObject {
  id: root

  property var currentRoute: null
  property var snapshotRoute: null
  property var requestRoute: null
  property var downloadRoute: null
  property string directory: ""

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

  function downloadResult(path, success, detail) {
    const ok = success === true && typeof path === "string" && path !== "";
    return {
      ok: ok,
      path: ok ? path : "",
      error: ok ? "" : detail?.reason || "Could not save the wallpaper"
    };
  }

  function downloadBasename(fileName) {
    const basename = typeof fileName === "string" ? fileName.split(/[\\/]/).pop() : "";
    return basename && basename !== "." && basename !== ".." && !/[\x00-\x1f\x7f]/.test(basename) ? basename : "";
  }

  function download(url: string, fileName: string, onDone): void {
    let pending = typeof onDone === "function";
    function settle(path, ok, detail) {
      if (!pending)
        return;
      pending = false;
      onDone(root.downloadResult(path, ok, detail));
    }
    const basename = root.downloadBasename(fileName);
    if (!/^https?:\/\//i.test(url))
      Qt.callLater(settle, "", false, {
                     reason: "Expected an HTTP or HTTPS wallpaper URL"
                   });
    else if (!basename)
      Qt.callLater(settle, "", false, {
                     reason: "Invalid wallpaper file name"
                   });
    else if (!root.downloadRoute || root.downloadRoute(url, basename, settle) === false)
      Qt.callLater(settle, "", false, {
                     reason: "Wallpaper downloads are not available here"
                   });
  }
}
