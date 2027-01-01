import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import "FileChooserLayout.js" as ChooserLayout
import qs.Commons
import qs.Widgets

// Request-owned additions, visually distinct from the picker's permanent row.
Rectangle {
  id: root
  required property var request
  property Item popupBounds: Overlay.overlay
  property real maximumHeight: Overlay.overlay ? Overlay.overlay.height / 4 : Infinity
  readonly property real rowHeight: Style.baseWidgetSize * 1.1 * Style.uiScaleRatio
  Layout.minimumWidth: 0
  Layout.minimumHeight: Math.min(implicitHeight, rowHeight + Style.margin2L + Style.borderS)
  Layout.maximumHeight: implicitHeight
  // The scrollable band yields to the listing and footer on a small output.
  // maximumHeight still prevents it from growing past its natural height.
  Layout.fillHeight: true
  implicitHeight: Math.min(maximumHeight, flow.height + Style.margin2L + Style.borderS)
  color: AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant)

  function controlGeometry() {
    return Array.from(flow.children).filter(item => item.visible && item.width > 0 && item.height > 0).map(item => {
      var rect = item.mapToItem(root, 0, 0, item.width, item.height);
      return {
        x: rect.x,
        y: rect.y,
        width: rect.width,
        height: rect.height
      };
    });
  }
  function scrollState(target) {
    return scroll.scrollState(target);
  }

  function choiceGeometry() {
    var centers = [];
    for (var i = 0; i < choices.count; ++i) {
      var delegate = choices.itemAt(i);
      if (delegate && delegate.item)
        centers.push(delegate.item.controlCenter(root));
    }
    return centers;
  }

  function choiceValuesFit() {
    for (var i = 0; i < choices.count; ++i) {
      var delegate = choices.itemAt(i);
      if (!delegate || !delegate.item || delegate.item.valueElided)
        return false;
    }
    return true;
  }

  ChooserScrollView {
    id: scroll
    accessibleName: root.request.appOptionsLabel
    anchors.fill: parent
    anchors.margins: Style.marginL
    contentHeight: flow.height
    Flow {
      id: flow
      width: scroll.availableWidth
      height: childrenRect.height
      spacing: Style.marginL
      RowLayout {
        width: ChooserLayout.boundedOptionWidth(implicitWidth, flow.width)
        height: root.rowHeight
        spacing: Style.marginM
        AtmoAppIcon {
          visible: root.request.appIcon !== ""
          Layout.preferredWidth: Math.round(Style.fontSizeL * Style.uiScaleRatio)
          Layout.preferredHeight: Layout.preferredWidth
          size: Layout.preferredWidth
          name: root.request.appIcon
          fallbackName: ""
        }
        NText {
          Layout.fillWidth: true
          text: root.request.appOptionsLabel
          elide: Text.ElideRight
          pointSize: Style.fontSizeM
          color: AtmoColor.mOnSurfaceVariant
        }
      }
      Repeater {
        id: choices
        model: root.request.choices
        Loader {
          id: choice
          required property var modelData
          width: item ? ChooserLayout.boundedOptionWidth(item.implicitWidth, flow.width) : 0
          height: item ? item.implicitHeight : 0
          sourceComponent: modelData[2].length ? menuChoice : booleanChoice
          Component {
            id: menuChoice
            Item {
              id: optionGroup
              width: choice.width
              implicitWidth: optionLabel.implicitWidth + menuControl.implicitWidth + optionFlow.spacing
              implicitHeight: optionFlow.height
              readonly property bool valueElided: menuControl.valueElided
              function controlCenter(relativeTo) {
                return menuControl.mapToItem(relativeTo, 0, menuControl.height / 2).y;
              }
              Flow {
                id: optionFlow
                width: optionGroup.width
                height: childrenRect.height
                spacing: Style.marginM
                NText {
                  id: optionLabel
                  width: ChooserLayout.boundedOptionWidth(implicitWidth, choice.width)
                  height: root.rowHeight
                  verticalAlignment: Text.AlignVCenter
                  elide: Text.ElideRight
                  text: choice.modelData[1]
                }
                ChooserComboBox {
                  id: menuControl
                  popupBounds: root.popupBounds
                  width: ChooserLayout.boundedOptionWidth(implicitWidth, choice.width)
                  height: root.rowHeight
                  accessibleName: choice.modelData[1]
                  model: choice.modelData[2].map(pair => ({
                    key: pair[0],
                    name: pair[1]
                  }))
                  currentKey: root.request.choiceValues[choice.modelData[0]] || ""
                  minimumWidth: 120
                  onSelected: key => root.request.setChoice(choice.modelData[0], key)
                }
              }
            }
          }
          Component {
            id: booleanChoice
            ChooserCheckBox {
              id: toggle
              width: choice.width
              implicitHeight: root.rowHeight
              label: choice.modelData[1]
              checked: root.request.choiceValues[choice.modelData[0]] === "true"
              onToggled: value => root.request.setChoice(choice.modelData[0], value ? "true" : "false")
            }
          }
        }
      }
    }
  }
  Rectangle {
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    height: Style.borderS
    color: AtmoColor.mOutline
  }
}
