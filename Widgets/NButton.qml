import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Helpers/ActivationKey.js" as ActivationKey
import qs.Commons
import qs.Services.UI

Item {
  id: root
  property alias tooltipApi: tooltipHost.api
  HostTooltip {
    id: tooltipHost
  }

  // Public properties
  property string text: ""
  property var icon: ""
  property var tooltipText
  property color backgroundColor: AtmoColor.mPrimary
  property color textColor: AtmoColor.mOnPrimary
  property color hoverColor: AtmoColor.mHover
  property color textHoverColor: AtmoColor.mOnHover
  property real fontSize: Style.fontSizeM
  property int fontWeight: Style.fontWeightSemiBold
  property real iconSize: Style.fontSizeL
  property bool outlined: false
  property bool keyboardAccessible: false
  property color focusBorderColor: AtmoColor.mPrimary
  property int horizontalAlignment: Qt.AlignHCenter
  property real buttonRadius: Style.iRadiusS
  property bool elideText: false
  readonly property bool textElided: buttonLabel.truncated

  // Signals
  signal clicked
  signal rightClicked
  signal middleClicked
  signal entered
  signal exited

  // Internal properties
  property bool hovered: false
  readonly property color contentColor: {
    if (!root.enabled) {
      return AtmoColor.mOnSurfaceVariant;
    }
    if (root.hovered) {
      return root.textHoverColor;
    }
    if (root.outlined) {
      return root.backgroundColor;
    }
    return root.textColor;
  }

  // Dimensions - include margin so border renders cleanly at fractional scales
  implicitWidth: bg.implicitWidth + 2 * Style.borderS
  implicitHeight: bg.implicitHeight + 2 * Style.borderS

  opacity: enabled ? 1.0 : 0.6
  activeFocusOnTab: keyboardAccessible && visible && enabled
  Accessible.role: keyboardAccessible ? Accessible.Button : Accessible.NoRole
  Accessible.name: keyboardAccessible ? root.text : ""
  Accessible.onPressAction: {
    if (root.keyboardAccessible)
      root.activate();
  }
  Keys.enabled: keyboardAccessible && visible && enabled
  Keys.onPressed: event => {
    if (ActivationKey.isActivation(event))
      root.activate();
  }

  function activate() {
    if (visible && enabled)
      clicked();
  }

  Rectangle {
    id: bg
    anchors.fill: parent
    anchors.margins: Style.borderS

    implicitWidth: contentRow.implicitWidth + (root.fontSize * 2)
    implicitHeight: contentRow.implicitHeight + (root.fontSize)

    radius: root.buttonRadius
    color: {
      if (!root.enabled)
        return root.outlined ? "transparent" : Qt.lighter(AtmoColor.mSurfaceVariant, 1.2);
      if (root.hovered)
        return root.hoverColor;
      return root.outlined ? "transparent" : root.backgroundColor;
    }

    border.width: root.keyboardAccessible && root.activeFocus && root.visible && root.enabled ? Style.borderM : (root.outlined ? Style.borderS : 0)
    border.color: {
      if (!root.enabled)
        return AtmoColor.mOutline;
      if (root.keyboardAccessible && root.activeFocus)
        return root.focusBorderColor;
      if (root.hovered)
        return root.hoverColor;
      return root.outlined ? root.backgroundColor : "transparent";
    }

    Behavior on color {
      enabled: !AtmoColor.isTransitioning
      ColorAnimation {
        duration: Style.animationFast
        easing.type: Easing.OutCubic
      }
    }

    Behavior on border.color {
      enabled: !AtmoColor.isTransitioning
      ColorAnimation {
        duration: Style.animationFast
        easing.type: Easing.OutCubic
      }
    }

    // Content
    RowLayout {
      id: contentRow
      width: root.elideText ? Math.max(0, Math.min(implicitWidth, bg.width - root.fontSize * 2)) : implicitWidth
      anchors.verticalCenter: parent.verticalCenter
      anchors.left: root.horizontalAlignment === Qt.AlignLeft ? parent.left : undefined
      anchors.horizontalCenter: root.horizontalAlignment === Qt.AlignHCenter ? parent.horizontalCenter : undefined
      anchors.leftMargin: root.horizontalAlignment === Qt.AlignLeft ? Style.marginL : 0
      spacing: Style.marginXS

      // Icon (optional)
      AtmoIcon {
        Layout.alignment: Qt.AlignVCenter
        visible: root.icon !== ""
        icon: root.icon
        pointSize: root.iconSize
        color: root.contentColor

        Behavior on color {
          enabled: !AtmoColor.isTransitioning
          ColorAnimation {
            duration: Style.animationFast
            easing.type: Easing.OutCubic
          }
        }
      }

      // Text
      NText {
        id: buttonLabel
        Layout.fillWidth: root.elideText
        Layout.alignment: Qt.AlignVCenter
        visible: root.text !== ""
        text: root.text
        pointSize: root.fontSize
        font.weight: root.fontWeight
        color: root.contentColor

        Behavior on color {
          enabled: !AtmoColor.isTransitioning
          ColorAnimation {
            duration: Style.animationFast
            easing.type: Easing.OutCubic
          }
        }
      }
    }

    // Mouse interaction
    MouseArea {
      id: mouseArea
      anchors.fill: parent
      enabled: root.enabled
      hoverEnabled: true
      acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
      cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor

      onEntered: {
        root.hovered = root.enabled ? true : false;
        root.entered();
        if (root.hovered && root.tooltipText && (!Array.isArray(root.tooltipText) || root.tooltipText.length > 0)) {
          tooltipHost.show(root, root.tooltipText);
        }
      }
      onExited: {
        root.hovered = false;
        root.exited();
        if (root.tooltipText && (!Array.isArray(root.tooltipText) || root.tooltipText.length > 0)) {
          tooltipHost.hide(root);
        }
      }
      onPressed: mouse => {
        if (root.tooltipText && (!Array.isArray(root.tooltipText) || root.tooltipText.length > 0)) {
          tooltipHost.hide(root);
        }
        if (mouse.button === Qt.LeftButton) {
          root.activate();
        } else if (mouse.button == Qt.RightButton) {
          root.rightClicked();
        } else if (mouse.button == Qt.MiddleButton) {
          root.middleClicked();
        }
      }

      onCanceled: {
        root.hovered = false;
        if (root.tooltipText && (!Array.isArray(root.tooltipText) || root.tooltipText.length > 0)) {
          tooltipHost.hide(root);
        }
      }
    }
  }
}
