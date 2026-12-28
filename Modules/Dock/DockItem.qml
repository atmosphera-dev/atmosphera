pragma ComponentBehavior: Bound

import QtQuick
import "../../Helpers/DockLayout.js" as DockLayout
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons

// One entry of a dock: an app, the launcher or the divider. It is as long as its
// icon is shown and as deep as the dock's background; a magnified icon grows out
// of it, away from the screen edge.
Item {
  id: root
  objectName: "dockItem"

  // {id, kind, row}; null for a moment while the entry is on its way out.
  property var entry: null
  property string position: "bottom"
  property int iconSize: 0
  // The largest scale this icon will be shown at.
  property real peak: 1
  property real shownSize: iconSize
  property real pixelRatio: 1
  property bool highlighted: false
  property bool lifted: false
  property var activeWindow: null
  property var recentWindows: []
  property var launcherLook: null

  signal pressed

  readonly property bool isApp: entry?.kind === "app"
  readonly property bool isLauncher: entry?.kind === "launcher"
  readonly property bool isDivider: entry?.kind === "divider"
  readonly property string appId: entry?.row?.appId ?? ""
  // What tooltips and menus that hang on this item stay valid for.
  readonly property var presentationIdentity: isApp ? appId : entry?.id
  readonly property var toplevels: entry?.row?.toplevels ?? []
  readonly property int focusedIndex: activeWindow ? toplevels.indexOf(activeWindow) : -1
  readonly property bool active: focusedIndex >= 0
  readonly property string name: isLauncher ? I18n.tr("actions.open-launcher") : isApp ? entry.row.name : ""
  readonly property string title: isApp ? DockModel.windowTitle(entry.row, recentWindows) : name

  readonly property bool vertical: DockLayout.isVertical(position)
  readonly property int edgePadding: DockLayout.edgePadding(iconSize)

  // Where something `length` x `depth` belongs: centered along the dock, at
  // `distance` from the screen-edge side.
  function placed(length: real, distance: real, depth: real): rect {
    const place = DockLayout.edgeRect(position, width, height, ((vertical ? height : width) - length) / 2, length, distance, depth);
    return Qt.rect(place.x, place.y, place.width, place.height);
  }

  Accessible.role: isDivider ? Accessible.Separator : Accessible.Button
  Accessible.name: name
  Accessible.description: title !== name ? title : ""
  Accessible.onPressAction: root.pressed()

  Item {
    id: holder
    readonly property rect place: root.placed(root.shownSize, root.edgePadding, root.shownSize)
    readonly property bool magnified: root.shownSize !== root.iconSize
    x: magnified ? place.x : onPixel(root.x, place.x)
    y: magnified ? place.y : onPixel(root.y, place.y)
    width: place.width
    height: place.height
    visible: !root.isDivider

    // A resting icon is drawn pixel for pixel, at any scale of the screen.
    function onPixel(start: real, offset: real): real {
      return DockLayout.onPixel(start + offset, root.pixelRatio) - start;
    }

    // Feedback where icons don't magnify, and for the icon being dragged
    scale: root.lifted ? 1.1 : root.highlighted && root.peak === 1 ? 1.15 : 1.0
    Behavior on scale {
      NumberAnimation {
        duration: Style.animationNormal
        easing.type: Easing.OutBack
        easing.overshoot: 1.2
      }
    }

    // Two pictures, each loaded once, of which one is seen. The resting one comes
    // from the theme's file for its own size and is drawn pixel for pixel; the
    // large one is only ever drawn smaller. It waits for the resting one, so a
    // full dock doesn't ask for twice as many pictures at once, and until it is
    // there the resting one is enlarged.
    readonly property bool enlarged: magnified && (large.item?.ready ?? false)
    Picture {
      id: resting
      anchors.alignWhenCentered: !holder.magnified
      width: root.iconSize
      scale: root.shownSize / root.iconSize
      opacity: holder.enlarged ? 0 : 1
    }

    Loader {
      id: large
      anchors.centerIn: parent
      anchors.alignWhenCentered: false
      active: root.peak > 1 && resting.ready
      sourceComponent: Picture {
        width: root.largeSize
        opacity: holder.enlarged ? 1 : 0
        scale: root.shownSize / width
      }
    }
  }

  readonly property int largeSize: Math.ceil(iconSize * peak)

  component Picture: DockIcon {
    anchors.centerIn: parent
    height: width
    pixelRatio: root.pixelRatio
    iconName: root.isApp ? ThemeIcons.iconNameForAppId(root.appId.toLowerCase()) : ""
    running: root.toplevels.length > 0
    active: root.active
    launcherLook: root.isLauncher ? root.launcherLook : null
  }

  DockIndicator {
    id: indicator
    readonly property real length: root.vertical ? implicitHeight : implicitWidth
    readonly property real depth: root.vertical ? implicitWidth : implicitHeight
    // Centered between icon and screen-edge side; one that is deeper than that
    // room lies over the icon instead of leaving the dock.
    readonly property rect place: root.placed(length, Math.max(Style.borderM, Math.round((root.edgePadding - depth) / 2)), depth)
    x: Math.round(place.x)
    y: Math.round(place.y)
    vertical: root.vertical
    iconSize: root.iconSize
    windowCount: root.toplevels.length
    focusedIndex: root.focusedIndex
    style: DockModel.indicatorStyle(windowCount, root.active, Settings.data.dock.groupIndicatorStyle, Settings.data.dock.inactiveIndicators)
  }

  Rectangle {
    readonly property rect place: root.placed(Style.borderS, root.edgePadding, root.iconSize)
    x: Math.round(place.x)
    y: Math.round(place.y)
    width: place.width
    height: place.height
    visible: root.isDivider
    color: Qt.alpha(AtmoColor.mOutline, 0.7)
  }
}
