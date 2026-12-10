import QtQuick

// The host supplies the routes. A facade constructed without a writer cannot
// submit wallpaper changes, and never falls back to the native shell.
QtObject {
  id: root

  property var currentRoute: null
  property var snapshotRoute: null
  property var requestRoute: null
  property var downloadRoute: null
  property var navigationRoute: null
  property string directory: ""
  property var favoriteRoute: null
  property var setFavoriteRoute: null
  property var favoritePaths: []
  property string favoriteAppearance: ""
  property bool favoriteLinkedAppearances: false

  signal changed(string screenName, string path)
  signal favoritesChanged(string path)

  function favorite(path: string): var {
    const entry = root.favoriteRoute?.(path);
    if (!entry)
      return null;
    return {
      appearance: entry.appearance === "dark" || (entry.appearance !== "light" && entry.darkMode === true) ? "dark" : "light",
      paletteColors: Array.from(entry.paletteColors ?? [])
    };
  }

  function isFavorite(path: string): bool {
    return !!root.favoriteRoute?.(path);
  }

  function setFavorite(path: string, on): bool {
    return path.startsWith("/") && typeof on === "boolean" && root.setFavoriteRoute?.(path, on) === true;
  }

  function current(screenName: string): string {
    return root.currentRoute?.(screenName) ?? "";
  }

  function snapshot(): var {
    return root.snapshotRoute?.() ?? ({});
  }

  function navigationCommand(event): string {
    return root.navigationRoute?.(event) ?? "";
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
    const result = {
      ok: ok,
      path: ok ? path : "",
      error: ok ? "" : detail?.reason || "Could not save the wallpaper"
    };
    if (!ok && detail?.code)
      result.code = detail.code;
    return result;
  }

  function downloadBasename(fileName) {
    const basename = typeof fileName === "string" ? fileName.split(/[\\/]/).pop() : "";
    return basename && basename !== "." && basename !== ".." && !/[\x00-\x1f\x7f]/.test(basename) ? basename : "";
  }

  function isExpectedSha256(value) {
    return typeof value === "string" && /^[0-9a-fA-F]{64}$/.test(value);
  }

  function download(url: string, fileName: string, onDone, sha256): void {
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
    else if (sha256 !== undefined && !root.isExpectedSha256(sha256))
      Qt.callLater(settle, "", false, {
                     code: "invalid-checksum",
                     reason: "Expected a 64-digit wallpaper SHA-256"
                   });
    else if (!root.downloadRoute || root.downloadRoute(url, basename, settle, sha256) === false)
      Qt.callLater(settle, "", false, {
                     reason: "Wallpaper downloads are not available here"
                   });
  }
}
