pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Services.UI

RowLayout {
  id: root

  property alias tooltipApi: tooltipRoute.api
  HostTooltip {
    id: tooltipRoute
  }

  property string label: I18n.tr("common.select-color")
  property string description: I18n.tr("common.select-color-description")
  property string tooltip: ""
  property string currentKey: ""
  // A host that passes requestKey owns currentKey: the control only asks for a key and
  // the host may refuse. Without it the control keeps the chosen key itself.
  property var requestKey: null
  property var defaultValue: undefined
  property var noneColor: undefined      // color declared as var so we can nullify
  property var noneOnColor: undefined    // color declared as var so we can nullify

  readonly property bool isValueChanged: (defaultValue !== undefined) && (currentKey !== defaultValue)
  readonly property string indicatorTooltip: {
    I18n.tr("panels.indicator.default-value", {
              "value": defaultValue === "" ? "(empty)" : String(defaultValue)
            });
  }

  readonly property int diameter: Style.baseWidgetSize * 0.9 * Style.uiScaleRatio

  signal selected(string key)

  function submitKey(key: string): void {
    if (root.requestKey !== null) {
      root.requestKey(key);
    } else {
      root.currentKey = key;
      root.selected(key);
    }
  }

  NLabel {
    label: root.label
    description: root.description
    showIndicator: root.isValueChanged
    indicatorTooltip: root.indicatorTooltip
  }

  RowLayout {
    id: colourRow

    opacity: enabled ? 1.0 : 0.6
    Layout.minimumWidth: root.diameter * AtmoColor.colorKeyModel.length

    Repeater {
      model: AtmoColor.colorKeyModel

      Rectangle {
        id: colorCircle
        required property var modelData

        property bool isSelected: root.currentKey === modelData.key
        property bool isHovered: circleMouseArea.containsMouse

        Layout.alignment: Qt.AlignHCenter
        implicitWidth: root.diameter
        implicitHeight: root.diameter
        radius: root.diameter * 0.5
        color: (modelData.key === "none" && root.noneColor !== undefined) ? root.noneColor : AtmoColor.resolveColorKey(modelData.key)
        border.color: (isSelected || isHovered) ? AtmoColor.mOnSurface : AtmoColor.mOutline
        border.width: Style.borderM

        MouseArea {
          id: circleMouseArea

          anchors.fill: parent
          hoverEnabled: true
          cursorShape: Qt.PointingHandCursor
          onEntered: tooltipRoute.show(colorCircle, modelData.name)
          onExited: tooltipRoute.hide(colorCircle)
          onClicked: root.submitKey(modelData.key)
        }

        AtmoIcon {
          anchors.centerIn: parent
          icon: Icon.check
          pointSize: Math.max(Style.fontSizeXS, colorCircle.width * 0.4)
          color: (modelData.key === "none" && root.noneOnColor !== undefined) ? root.noneOnColor : AtmoColor.resolveOnColorKey(modelData.key)
          font.weight: Style.fontWeightBold
          visible: colorCircle.isSelected
        }

        Behavior on border.color {
          ColorAnimation {
            duration: Style.animationFast
          }
        }
      }
    }
  }
}
