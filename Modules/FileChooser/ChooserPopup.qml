import QtQuick
import QtQuick.Controls
import "FileChooserLayout.js" as ChooserLayout

// The consumer supplies its input surface, not knowledge of a dialog ancestor.
// Embedded browsers default to their window's overlay as before.
Popup {
  id: root
  property Item popupBounds: Overlay.overlay
  // The button owns x and outside presses; its full row can own y.
  property Item anchorItem: parent
  property bool opensAtPoint: false
  property bool preferAbove: false
  property point anchorPosition: Qt.point(0, parent ? parent.height : 0)
  readonly property rect availableBounds: mappedBounds()
  readonly property rect anchorRect: mappedRect(anchorItem)
  readonly property var boundedGeometry: ChooserLayout.boundPopup(anchorPosition, {
                                                                    width: implicitWidth,
                                                                    height: implicitHeight
                                                                  }, availableBounds, opensAtPoint || !parent ? null : anchorRect, preferAbove)
  // Its content lives in the overlay, so disabling the owner doesn't reach it.
  readonly property bool ownerEnabled: parent?.enabled ?? true
  onOwnerEnabledChanged: if (!ownerEnabled)
                           close()
  popupType: Popup.Item
  x: boundedGeometry.x
  y: boundedGeometry.y
  width: boundedGeometry.width
  height: boundedGeometry.height

  function mappedBounds() {
    return mappedRect(popupBounds);
  }
  function mappedRect(source) {
    if (!source || !parent)
      return Qt.rect(0, 0, implicitWidth, implicitHeight);
    // mapToItem itself isn't notifying. Read both ancestor paths so scrolling,
    // reparenting, resizing and layout changes also update an already-open popup.
    for (var item = parent; item; item = item.parent) {
      void item.x;
      void item.y;
      void item.width;
      void item.height;
    }
    for (var bound = source; bound; bound = bound.parent) {
      void bound.x;
      void bound.y;
      void bound.width;
      void bound.height;
    }
    return source.mapToItem(parent, 0, 0, source.width, source.height);
  }
}
