import QtQuick
import QtQuick.Controls as QQC
import Quickshell 1.0
import Quickshell.Io
import Quickshell.Wayland
import Quickshell.Widgets
import "private" as Local
import qs.Commons as Core
import qs.Services.UI as UI

Item {
  id: root
  required property var pluginApi
  property var launcher
  readonly property var layout: pluginApi.layoutFor(root)
  implicitWidth: layout?.capsuleHeight ?? 0
  readonly property var language: Core.Settings.data.general.language
  readonly property var localStyle: Local.Style
  readonly property string text: "import Quickshell.Services.Pam; Core.AtmoColor.mPrimary"
  function shadow(Core, Panels) {
    return Core.Style.current + Panels.getPanel("private");
  }
  function updateProvider() {
    launcher.updateResults();
    return UI.PanelService.isKeybindRecording;
  }
  QQC.ToolTip.text: "Private help"
}
