import QtQuick
import QtQuick.Layouts
import "FilePlaceLayout.js" as PlaceLayout
import qs.Commons
import qs.Widgets

// Input belongs to the place; presentation belongs to the shared sidebar entry.
Item {
  id: root
  property alias tooltipApi: tooltipRoute.api
  HostTooltip {
    id: tooltipRoute
  }
  NInputGuard {
    target: root
  }
  property string text: ""
  property var icon: Icon.filepickerFolder
  property bool selected: false
  readonly property real inset: entry.inset
  readonly property bool textTruncated: entry.truncated
  readonly property var textStyle: ({
                                      family: entry.font.family,
                                      weight: entry.font.weight
                                    })
  property string tooltipText: ""
  property bool reorderEnabled: false
  property point _pressPosition: Qt.point(0, 0)
  property bool _dragging: false
  property bool _dragged: false
  signal clicked
  signal contextRequested
  signal dragStarted
  signal dragMoved(point position)
  signal dragFinished(point position)
  signal dragCancelled
  function beginPointer(position) {
    _pressPosition = position;
    _dragging = false;
    _dragged = false;
  }
  function movePointer(position) {
    if (!reorderEnabled || !(pointer.pressedButtons & Qt.LeftButton))
      return;
    if (!_dragging && PlaceLayout.dragThreshold(_pressPosition, position, Qt.styleHints.startDragDistance)) {
      _dragging = true;
      _dragged = true;
      tooltipRoute.hide(root, root);
      forceActiveFocus();
      dragStarted();
    }
    if (_dragging)
      dragMoved(position);
  }
  function finishPointer(position) {
    if (_dragging)
      dragFinished(position);
    _dragging = false;
  }
  function cancelPointer() {
    if (_dragging)
      dragCancelled();
    _dragging = false;
  }
  implicitHeight: entry.implicitHeight
  activeFocusOnTab: true
  Accessible.role: Accessible.Button
  Accessible.name: text
  Accessible.description: tooltipText
  Accessible.selected: selected
  Accessible.onPressAction: clicked()
  Keys.onReturnPressed: clicked()
  Keys.onEnterPressed: clicked()
  Keys.onSpacePressed: clicked()
  Keys.onPressed: event => {
    if (event.key === Qt.Key_Menu || (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier))) {
      contextRequested();
      event.accepted = true;
    }
  }
  NSidebarEntry {
    id: entry
    anchors.fill: parent
    icon: root.icon
    text: root.text
    selected: root.selected
    hovered: pointer.containsMouse
  }
  Rectangle {
    anchors.fill: parent
    radius: Style.iRadiusS
    color: "transparent"
    border.width: root.activeFocus ? Style.borderM : 0
    border.color: entry.filled ? entry.foreground : AtmoColor.mPrimary
  }
  MouseArea {
    id: pointer
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    cursorShape: Qt.PointingHandCursor
    preventStealing: root.reorderEnabled
    onPressed: mouse => root.beginPointer(Qt.point(mouse.x, mouse.y))
    onPositionChanged: mouse => root.movePointer(Qt.point(mouse.x, mouse.y))
    onReleased: mouse => root.finishPointer(Qt.point(mouse.x, mouse.y))
    onCanceled: root.cancelPointer()
    onEntered: if (root.tooltipText)
                 tooltipRoute.show(root, root.tooltipText)
    onExited: if (root.tooltipText)
                tooltipRoute.hide(root, root)
    onClicked: mouse => {
      if (root._dragged)
        return;
      if (root.tooltipText)
        tooltipRoute.hide(root, root);
      root.forceActiveFocus();
      if (mouse.button === Qt.RightButton)
        root.contextRequested();
      else
        root.clicked();
    }
  }
}
