import QtQuick
import "Helpers/LauncherSelection.js" as LauncherSelection
import qs.Commons

// The active provider's preview of the selected result, for either launcher host.
Loader {
  id: root

  // LauncherCore's selection; every new object is a possible change
  required property var selection
  property string _loadedPath: ""

  source: active ? LauncherSelection.previewPath(selection) : ""

  // Providers run after the change is complete: one that changes the selection
  // again would otherwise do so inside this binding, which drops that change.
  onSelectionChanged: Qt.callLater(show)
  onLoaded: {
    _loadedPath = LauncherSelection.previewPath(selection);
    Qt.callLater(show);
  }

  function show(): void {
    const shown = selection;
    const child = item;
    // Another provider's component is about to replace this one.
    if (!child || !shown || (shown.item && LauncherSelection.previewPath(shown) !== _loadedPath))
      return;
    let data = null;
    try {
      data = LauncherSelection.previewData(shown);
    } catch (error) {
      Logger.w("Launcher", "The provider could not describe the selected result for its preview");
    }
    // The provider may have changed the selection meanwhile; that change is
    // shown next.
    if (shown !== selection || child !== item || LauncherSelection.samePreview(child.currentItem, data))
      return;
    child.currentItem = data;
  }
}
