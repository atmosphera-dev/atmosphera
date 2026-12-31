import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

// The existing NButton, with keyboard and focus presentation for this window.
NButton {
  id: root
  NInputGuard {
    target: root
  }
  property bool primary: false
  readonly property bool iconOnly: text === ""
  // An icon-only action has one square slot, centred by NButton's content row.
  Layout.preferredWidth: text === "" ? implicitHeight : -1
  Layout.minimumWidth: text === "" ? implicitHeight : implicitWidth
  Layout.maximumWidth: text === "" ? implicitHeight : Infinity
  width: text === "" ? implicitHeight : implicitWidth
  keyboardAccessible: true
  focusBorderColor: primary ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
  backgroundColor: primary ? AtmoColor.mPrimary : "transparent"
  textColor: primary ? AtmoColor.mOnPrimary : AtmoColor.mOnSurface
  fontWeight: Style.fontWeightMedium
  Accessible.name: text || String(tooltipText || "")
}
