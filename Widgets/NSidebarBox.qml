import QtQuick
import qs.Commons

NBox {
  property bool card: Style.sidebarCard

  radius: card ? Style.radiusM : 0
  color: card ? AtmoColor.mSurfaceVariant : "transparent"
  border.color: card ? Style.boxBorderColor : "transparent"
}
