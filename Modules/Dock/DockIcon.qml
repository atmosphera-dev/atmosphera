import QtQuick
import Quickshell
import "../../Helpers/DockLayout.js" as DockLayout
import qs.Commons
import qs.Services.System
import qs.Widgets

// The picture of a launcher or an app, drawn for one size.
Item {
  id: root

  // A name from the icon theme; empty for an app without one.
  property string iconName: ""
  property real pixelRatio: 1
  property bool running: false
  property bool active: false
  // Set for the launcher, from DockModel.launcherLook().
  property var launcherLook: null

  // Whether the picture can be seen.
  readonly property bool ready: picture.item?.ready ?? false
  // Whether nothing is on its way: it is ready, can't be loaded, or there is nothing
  // to load.
  readonly property bool settled: !(picture.item?.loading ?? true)

  // Exactly in proportion, so a file keeps its pixels when width and ratio change
  // together. Rounded sizes would load it again.
  readonly property real glyphFileSize: width * 0.9375

  readonly property color _launcherColor: AtmoColor.resolveColorKey(launcherLook?.color ?? "none")

  Loader {
    id: picture
    anchors.fill: parent
    sourceComponent: !root.launcherLook ? appIcon : root.launcherLook.distroLogo ? distroLogo : root.launcherLook.icon ? launcherGlyph : shellLogo
  }

  Component {
    id: shellLogo
    AtmoImage {
      readonly property bool ready: status === Image.Ready
      readonly property bool loading: status === Image.Loading
      source: Quickshell.shellDir + "/Assets/Logo/atmosphera.png"
      // In its own colors unless one was chosen
      alphaMaskTint: root.launcherLook?.color === "none" ? null : root._launcherColor
    }
  }

  Component {
    id: launcherGlyph
    Item {
      readonly property bool ready: glyph.ready
      readonly property bool loading: glyph.loading
      AtmoIcon {
        id: glyph
        anchors.centerIn: parent
        icon: root.launcherLook?.icon ?? ""
        keepLoaded: true
        pointSize: root.width * 0.7
        applyUiScale: false
        fileSize: root.glyphFileSize
        color: root._launcherColor
      }
    }
  }

  Component {
    id: distroLogo
    Item {
      readonly property bool ready: logo.status === Image.Ready
      readonly property bool loading: logo.status === Image.Loading
      NImageIcon {
        id: logo
        anchors.centerIn: parent
        width: root.width * 0.8
        height: width
        source: HostService.osLogo
        visible: source !== ""
        smooth: true
        layer.enabled: visible
        layer.effect: ShaderEffect {
          property color targetColor: root._launcherColor
          property real colorizeMode: 2.0

          fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/appicon_colorize.frag.qsb")
        }
      }
    }
  }

  Component {
    id: appIcon
    Item {
      id: app
      // The theme answers at once, so this is never about an icon still loading.
      readonly property bool missing: themed.name === "" || themed.source === ""
      readonly property bool ready: missing ? standIn.ready : themed.status === Image.Ready
      readonly property bool loading: missing ? standIn.loading : themed.status === Image.Loading
      AtmoAppIcon {
        id: themed
        anchors.fill: parent
        name: root.iconName
        size: DockLayout.themeSize(root.width, root.pixelRatio)
        visible: !app.missing
        smooth: true

        // Dim kept apps that aren't running
        opacity: root.running ? 1.0 : Settings.data.dock.deadOpacity

        // Colorize every app but the active one
        layer.enabled: !root.active && Settings.data.dock.colorizeIcons
        layer.smooth: true
        layer.effect: ShaderEffect {
          property color targetColor: Settings.data.colorSchemes.darkMode ? AtmoColor.mOnSurface : AtmoColor.mSurfaceVariant
          property real colorizeMode: 0.0 // Dock mode (grayscale)

          fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/appicon_colorize.frag.qsb")
        }

        Behavior on opacity {
          NumberAnimation {
            duration: Style.animationFast
            easing.type: Easing.OutQuad
          }
        }
      }

      // For an app without an icon, or a theme that has neither it nor a stand-in
      AtmoIcon {
        id: standIn
        anchors.centerIn: parent
        visible: app.missing
        keepLoaded: app.missing
        icon: Icon.questionMark
        pointSize: root.width * 0.7
        applyUiScale: false
        fileSize: root.glyphFileSize
        color: root.active ? AtmoColor.mPrimary : AtmoColor.mOnSurfaceVariant
        opacity: root.running ? 1.0 : Settings.data.dock.deadOpacity

        Behavior on opacity {
          NumberAnimation {
            duration: Style.animationFast
            easing.type: Easing.OutQuad
          }
        }
      }
    }
  }
}
