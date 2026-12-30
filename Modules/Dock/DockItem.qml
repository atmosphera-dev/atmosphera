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
  // How far it is held above its place in the dock.
  property real raise: 0
  property real pixelRatio: 1
  // The scale of the screen, where that isn't always the ratio.
  property real screenScale: pixelRatio
  property bool highlighted: false
  property bool lifted: false
  // Faded, because its app is about to leave the dock.
  property bool leaving: false
  // Whether it bounces. Only the picture does; the item stays in its place.
  property bool starting: false
  // From this item's screen-edge side to the end of the area it may be drawn in.
  property real headroom: 0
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

  // Whether its pictures have been loaded, or can't be.
  readonly property bool settled: isDivider || (resting.settled && (!large.active || (large.item?.settled ?? false)))

  // Whether its name can be shown beside it: a bouncing icon needs that room.
  readonly property bool nameable: name !== "" && !starting && holder.jump === 0

  readonly property bool vertical: DockLayout.isVertical(position)
  readonly property int edgePadding: DockLayout.edgePadding(iconSize)
  // How far the icon, not bouncing, reaches from the background's screen-edge side.
  readonly property real farSide: raise + edgePadding + shownSize * (lifted ? (1 + DockLayout.LIFTED) / 2 : 1)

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

  // Always runs to the end of its fall, so the icon stops where it rests.
  SequentialAnimation {
    running: root.starting && !root.lifted && Style.animationNormal > 0
    loops: Animation.Infinite
    alwaysRunToEnd: true
    NumberAnimation {
      target: holder
      property: "jump"
      to: 1
      duration: Style.animationNormal
      easing.type: Easing.OutQuad
    }
    NumberAnimation {
      target: holder
      property: "jump"
      to: 0
      duration: Style.animationNormal
      easing.type: Easing.InQuad
    }
  }

  Item {
    id: holder
    // 0 on the ground, 1 at the top of a bounce
    property real jump: 0
    readonly property real room: root.headroom - root.edgePadding - root.shownSize * (1 + scale) / 2
    readonly property rect place: root.placed(root.shownSize, root.edgePadding + (jump > 0 ? jump * DockLayout.bounceHeight(root.iconSize, room) : 0), root.shownSize)
    readonly property bool magnified: root.shownSize !== root.iconSize
    x: magnified || jump > 0 ? place.x : onPixel(root.x, place.x)
    y: magnified || jump > 0 ? place.y : onPixel(root.y, place.y)
    width: place.width
    height: place.height
    visible: !root.isDivider
    opacity: root.leaving ? 0.5 : 1
    Behavior on opacity {
      NumberAnimation {
        duration: Style.animationFast
        easing.type: Easing.OutQuad
      }
    }

    // A resting icon is drawn pixel for pixel, at any scale of the screen.
    function onPixel(start: real, offset: real): real {
      return DockLayout.onPixel(start + offset, root.pixelRatio) - start;
    }

    // Feedback where icons don't magnify, and for the icon being dragged
    scale: root.lifted ? DockLayout.LIFTED : root.highlighted && root.peak === 1 ? 1.15 : 1.0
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
      size: root.iconSize
      opacity: holder.enlarged ? 0 : 1
    }

    Loader {
      id: large
      anchors.centerIn: parent
      anchors.alignWhenCentered: false
      active: root.peak > 1 && resting.ready
      sourceComponent: Picture {
        size: root.largeSize
        opacity: holder.enlarged ? 1 : 0
      }
    }
  }

  readonly property int largeSize: Math.ceil(iconSize * peak)

  component Picture: DockIcon {
    // The largest it is drawn. It has the pixels for that on this screen, whatever
    // the ratio is, or a new surface would load it again.
    property int size
    anchors.centerIn: parent
    width: size * (root.screenScale / root.pixelRatio)
    height: width
    scale: root.shownSize / width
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
    readonly property var fit: DockLayout.markFit(root.iconSize, depth, Style.borderM)
    readonly property rect place: root.placed(length * scale, fit.distance, depth * scale)
    x: Math.round(place.x)
    y: Math.round(place.y)
    transformOrigin: Item.TopLeft
    scale: fit.scale
    // It marks a place in the dock
    visible: !root.lifted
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
    visible: root.isDivider && root.shownSize > 0
    color: Qt.alpha(AtmoColor.mOutline, 0.7)
  }
}
