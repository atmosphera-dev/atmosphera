import QtQuick
import QtQuick.Layouts
import "FilePlaceLayout.js" as PlaceLayout
import qs.Commons
import qs.Widgets

// Sidebar places use line icons; the current place accents both icon and label.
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
  readonly property var textStyle: ({
                                      family: placeLabel.fontInfo.family,
                                      referenceFamily: placeFont.family,
                                      weight: placeLabel.font.weight
                                    })
  // Resolve the shell's normal text family before changing weight. An empty
  // family can otherwise select a different default face at Regular weight.
  NText {
    id: typography
    visible: false
  }
  FontInfo {
    id: placeFont
    font: typography.font
  }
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
  implicitHeight: Style.baseWidgetSize * 1.1 * Style.uiScaleRatio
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
  Rectangle {
    anchors.fill: parent
    radius: Style.iRadiusS
    color: root.selected ? Qt.alpha(AtmoColor.mPrimary, 0.18) : pointer.containsMouse ? Qt.alpha(AtmoColor.mOnSurface, 0.05) : "transparent"
    border.width: root.activeFocus ? Style.borderM : 0
    border.color: AtmoColor.mPrimary
  }
  RowLayout {
    anchors.fill: parent
    anchors.leftMargin: Style.marginM
    anchors.rightMargin: Style.marginM
    spacing: Style.marginS
    AtmoIcon {
      icon: root.icon
      pointSize: Style.fontSizeM
      color: root.selected ? AtmoColor.mPrimary : AtmoColor.mOnSurfaceVariant
    }
    NText {
      id: placeLabel
      Layout.fillWidth: true
      family: placeFont.family
      text: root.text
      elide: Text.ElideRight
      wrapMode: Text.NoWrap
      pointSize: Style.fontSizeM
      color: root.selected ? AtmoColor.mPrimary : AtmoColor.mOnSurface
      font.weight: root.selected ? Style.fontWeightSemiBold : Style.fontWeightRegular
    }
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
