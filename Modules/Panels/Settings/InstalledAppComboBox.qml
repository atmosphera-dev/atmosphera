import QtQuick
import Quickshell
import qs.Widgets

// Chooses one of the installed apps by name. Its key is the desktop file name.
NSearchableComboBox {
  id: root

  // Desktop file names that aren't offered.
  property var without: []

  model: ListModel {}

  function rebuild(): void {
    model.clear();
    const apps = Array.from(DesktopEntries.applications.values || []).filter(app => app && !app.noDisplay && !app.hidden && !without.includes(app.id));
    apps.sort((a, b) => (a.name || "").localeCompare(b.name || "")).forEach(app => model.append({
                                                                                                  key: app.id,
                                                                                                  name: app.name || app.id
                                                                                                }));
  }

  Component.onCompleted: rebuild()
  onWithoutChanged: rebuild()

  Connections {
    target: DesktopEntries.applications
    function onValuesChanged() {
      root.rebuild();
    }
  }
}
