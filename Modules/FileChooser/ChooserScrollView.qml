import QtQuick
import QtQuick.Controls
import qs.Services.Files

// Bounded content keeps its own size; focus stays visible through layout changes.
ScrollView {
  id: root
  property string accessibleName: ""
  Accessible.role: Accessible.Pane
  Accessible.name: accessibleName
  clip: true
  focusPolicy: Qt.NoFocus
  contentWidth: availableWidth
  ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
  ScrollBar.vertical: ScrollBar {
    Accessible.name: root.accessibleName
  }
  readonly property var focusedItem: Window.window?.activeFocusItem ?? null
  FileCallQueue {
    id: calls
  }
  onFocusedItemChanged: ensureVisible(focusedItem)
  onAvailableHeightChanged: calls.enqueue(ensureFocusedVisible)
  onAvailableWidthChanged: calls.enqueue(ensureFocusedVisible)
  onContentHeightChanged: calls.enqueue(ensureFocusedVisible)
  onContentWidthChanged: calls.enqueue(ensureFocusedVisible)

  Connections {
    target: root.focusedItem
    function onHeightChanged() {
      calls.enqueue(root.ensureFocusedVisible);
    }
    function onWidthChanged() {
      calls.enqueue(root.ensureFocusedVisible);
    }
    function onYChanged() {
      calls.enqueue(root.ensureFocusedVisible);
    }
    function onXChanged() {
      calls.enqueue(root.ensureFocusedVisible);
    }
  }

  function ensureFocusedVisible() {
    ensureVisible(focusedItem);
  }
  function ensureVisible(target) {
    for (var item = target; item; item = item.parent) {
      if (item !== contentItem)
        continue;
      var p = target.mapToItem(contentItem, 0, 0);
      if (p.y < 0)
        contentItem.contentY += p.y;
      else if (p.y + target.height > availableHeight)
        contentItem.contentY += p.y + target.height - availableHeight;
      contentItem.contentY = Math.max(0, Math.min(contentItem.contentY, contentHeight - availableHeight));
      return;
    }
  }
  function scrollState(target) {
    var r = mapToItem(target, 0, 0, width, height);
    return {
      x: r.x,
      y: r.y,
      width: r.width,
      height: r.height,
      contentHeight: contentHeight,
      contentY: contentItem.contentY
    };
  }
}
