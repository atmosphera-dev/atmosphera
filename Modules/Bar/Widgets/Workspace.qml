pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import QtQuick.Window
import Quickshell
import Quickshell.Io
import Quickshell.Widgets
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Services.Compositor
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  property ShellScreen screen
  property var pluginApi

  readonly property var layout: pluginApi?.layoutFor(root)

  // Widget properties passed from Bar.qml for per-instance settings
  property string widgetId: ""
  property string section: ""
  property int sectionWidgetIndex: -1
  property int sectionWidgetsCount: 0

  property var widgetMetadata: BarWidgetRegistry.widgetMetadata[widgetId] ?? {}
  // Explicit screenName property ensures reactive binding when screen changes
  readonly property string screenName: screen ? screen.name : ""
  property var widgetSettings: {
    if (section && sectionWidgetIndex >= 0 && screenName) {
      var widgets = Settings.getBarWidgetsForScreen(screenName)[section];
      if (widgets && sectionWidgetIndex < widgets.length) {
        return widgets[sectionWidgetIndex];
      }
    }
    return {};
  }

  readonly property string barPosition: layout?.barPosition ?? "none"
  readonly property bool isVertical: layout?.barIsVertical ?? false
  readonly property real barHeight: layout?.barHeight ?? 0
  readonly property real capsuleHeight: layout?.capsuleHeight ?? 0
  readonly property real barFontSize: layout?.barFontSize ?? 0

  readonly property string labelMode: (widgetSettings.labelMode !== undefined) ? widgetSettings.labelMode : widgetMetadata.labelMode
  readonly property bool hasLabel: (labelMode !== "none")
  readonly property string fontWeight: {
    var fontWeightSetting = (widgetSettings.fontWeight !== undefined) ? widgetSettings.fontWeight : widgetMetadata.fontWeight;

    if (fontWeightSetting === "regular")
      return root.pluginApi.theme.fontWeightRegular;
    if (fontWeightSetting === "medium")
      return root.pluginApi.theme.fontWeightMedium;
    if (fontWeightSetting === "semibold")
      return root.pluginApi.theme.fontWeightSemiBold;
    if (fontWeightSetting === "bold")
      return root.pluginApi.theme.fontWeightBold;
    return root.pluginApi.theme.fontWeightBold;
  }
  readonly property bool hideUnoccupied: (widgetSettings.hideUnoccupied !== undefined) ? widgetSettings.hideUnoccupied : widgetMetadata.hideUnoccupied
  readonly property bool followFocusedScreen: (widgetSettings.followFocusedScreen !== undefined) ? widgetSettings.followFocusedScreen : widgetMetadata.followFocusedScreen
  readonly property int characterCount: {
    const count = (widgetSettings.characterCount !== undefined) ? widgetSettings.characterCount : widgetMetadata.characterCount;
    return isVertical ? Math.min(count, 2) : count;
  }

  // Pill size setting (0.5-1.0 range)
  readonly property real pillSize: (widgetSettings.pillSize !== undefined) ? widgetSettings.pillSize : widgetMetadata.pillSize

  // When no label the pills are smaller
  readonly property real baseDimensionRatio: pillSize

  // Grouped mode (show applications) settings
  readonly property bool showApplications: (widgetSettings.showApplications !== undefined) ? widgetSettings.showApplications : widgetMetadata.showApplications
  readonly property bool showApplicationsHover: (widgetSettings.showApplicationsHover !== undefined) ? widgetSettings.showApplicationsHover : widgetMetadata.showApplicationsHover
  readonly property bool showLabelsOnlyWhenOccupied: (widgetSettings.showLabelsOnlyWhenOccupied !== undefined) ? widgetSettings.showLabelsOnlyWhenOccupied : widgetMetadata.showLabelsOnlyWhenOccupied
  readonly property bool colorizeIcons: (widgetSettings.colorizeIcons !== undefined) ? widgetSettings.colorizeIcons : widgetMetadata.colorizeIcons
  readonly property real unfocusedIconsOpacity: (widgetSettings.unfocusedIconsOpacity !== undefined) ? widgetSettings.unfocusedIconsOpacity : widgetMetadata.unfocusedIconsOpacity
  readonly property real groupedBorderOpacity: (widgetSettings.groupedBorderOpacity !== undefined) ? widgetSettings.groupedBorderOpacity : widgetMetadata.groupedBorderOpacity
  readonly property bool enableScrollWheel: (widgetSettings.enableScrollWheel !== undefined) ? widgetSettings.enableScrollWheel : widgetMetadata.enableScrollWheel
  readonly property bool reverseScroll: Settings.data.general.reverseScroll
  readonly property real iconScale: (widgetSettings.iconScale !== undefined) ? widgetSettings.iconScale : widgetMetadata.iconScale
  readonly property string focusedColor: (widgetSettings.focusedColor !== undefined) ? widgetSettings.focusedColor : widgetMetadata.focusedColor
  readonly property string occupiedColor: (widgetSettings.occupiedColor !== undefined) ? widgetSettings.occupiedColor : widgetMetadata.occupiedColor
  readonly property string emptyColor: (widgetSettings.emptyColor !== undefined) ? widgetSettings.emptyColor : widgetMetadata.emptyColor
  readonly property bool showBadge: (widgetSettings.showBadge !== undefined) ? widgetSettings.showBadge : widgetMetadata.showBadge

  // Only for grouped mode / show apps
  readonly property int baseItemSize: root.pluginApi.theme.toOdd(capsuleHeight * 0.8)
  readonly property int iconSize: root.pluginApi.theme.toOdd(baseItemSize * iconScale)
  readonly property real textRatio: 0.50

  function windowAnchorKey(win): string {
    return win && win.id !== undefined && win.id !== null ? String(win.id) : "";
  }

  // Helper to get the current window object from ID
  function getWindowById(windowId) {
    if (!windowId)
      return null;
    // Search directly in CompositorService to get the live window object
    for (var i = 0; i < CompositorService.windows.count; i++) {
      var win = CompositorService.windows.get(i);
      // Using loose equality on purpose (==)
      if (win && (win.id == windowId || win.address == windowId)) {
        return win;
      }
    }
    return null;
  }

  property bool isDestroying: false

  // Revision counter to force icon re-evaluation
  property int iconRevision: 0
  // Revision counter to force window list re-evaluation (for liveWindows binding in grouped mode)
  property int windowRevision: 0

  property ListModel localWorkspaces: ListModel {}
  // Keep the facade's ID type: niri uses exact strings, not JS numbers.
  property var lastFocusedWorkspaceId: null
  property real masterProgress: 0.0
  property bool effectsActive: false
  property color effectColor: root.pluginApi.theme.mPrimary

  property int horizontalPadding: root.pluginApi.theme.marginS
  property int spacingBetweenPills: root.pluginApi.theme.marginXS

  // Wheel scroll handling
  property int wheelAccumulatedDelta: 0
  property bool wheelCooldown: false

  signal workspaceChanged(var workspaceId, color accentColor)

  property bool isHovered: false
  readonly property bool _contextMenuOpen: pluginApi?._contextMenuOpen ?? false
  on_ContextMenuOpenChanged: {
    if (_contextMenuOpen) {
      hoverEval.stop();
      isHovered = true;
    } else {
      hoverEval.restart();
    }
  }

  HoverHandler {
    id: workspaceHoverHandler
    enabled: showApplications && showApplicationsHover
    onHoveredChanged: {
      if (hovered) {
        hoverEval.stop();
        isHovered = true;
      } else {
        hoverEval.restart();
      }
    }
  }

  Timer {
    id: hoverEval
    interval: 150
    repeat: false
    onTriggered: {
      isHovered = workspaceHoverHandler.hovered || root._contextMenuOpen;
    }
  }

  readonly property bool appVisible: showApplications && (!showApplicationsHover || root.isHovered)

  implicitWidth: appVisible ? (isVertical ? groupedGrid.implicitWidth : Math.round(groupedGrid.implicitWidth + horizontalPadding * hasLabel)) : (isVertical ? barHeight : computeWidth())
  implicitHeight: appVisible ? (isVertical ? Math.round(groupedGrid.implicitHeight + horizontalPadding * 0.6 * hasLabel) : barHeight) : (isVertical ? computeHeight() : barHeight)

  function getWorkspaceWidth(ws, activeOverride) {
    const d = Math.round(capsuleHeight * root.baseDimensionRatio);
    const isActive = activeOverride !== undefined ? activeOverride : ws.isActive;
    const factor = isActive ? 2.2 : 1;

    // Don't calculate text width if labels are off
    if (labelMode === "none") {
      return root.pluginApi.theme.toOdd(d * factor);
    }

    var displayText = ws.idx.toString();

    if (ws.name && ws.name.length > 0) {
      if (root.labelMode === "name") {
        displayText = ws.name.substring(0, characterCount);
      } else if (root.labelMode === "index+name") {
        displayText = ws.idx.toString() + " " + ws.name.substring(0, characterCount);
      }
    }

    const textWidth = displayText.length * (d * 0.4); // Approximate width per character
    const padding = d * 0.6;
    return root.pluginApi.theme.toOdd(Math.max(d * factor, textWidth + padding));
  }

  function getWorkspaceHeight(ws, activeOverride) {
    const d = Math.round(capsuleHeight * root.baseDimensionRatio);
    const isActive = activeOverride !== undefined ? activeOverride : ws.isActive;
    const factor = isActive ? 2.2 : 1;
    return root.pluginApi.theme.toOdd(d * factor);
  }

  function computeWidth() {
    let total = 0;
    for (var i = 0; i < localWorkspaces.count; i++) {
      const ws = localWorkspaces.get(i);
      total += getWorkspaceWidth(ws);
    }
    total += Math.max(localWorkspaces.count - 1, 0) * spacingBetweenPills;
    total += horizontalPadding * 2;
    return root.pluginApi.theme.toOdd(total);
  }

  function computeHeight() {
    let total = 0;
    for (var i = 0; i < localWorkspaces.count; i++) {
      const ws = localWorkspaces.get(i);
      total += getWorkspaceHeight(ws);
    }
    total += Math.max(localWorkspaces.count - 1, 0) * spacingBetweenPills;
    total += horizontalPadding * 2;
    return root.pluginApi.theme.toOdd(total);
  }

  function getFocusedLocalIndex() {
    for (var i = 0; i < localWorkspaces.count; i++) {
      if (localWorkspaces.get(i).isFocused === true)
        return i;
    }
    return -1;
  }

  function switchByOffset(offset) {
    if (localWorkspaces.count <= 1)
      return;
    var current = getFocusedLocalIndex();
    if (current < 0)
      current = 0;
    var next = (current + offset) % localWorkspaces.count;
    if (next < 0)
      next = localWorkspaces.count - 1;
    if (next === current)
      return;
    const ws = localWorkspaces.get(next);
    if (ws && ws.idx !== undefined)
      CompositorService.switchToWorkspace(ws);
  }

  // Helper function to normalize app IDs for case-insensitive matching
  function normalizeAppId(appId) {
    if (!appId || typeof appId !== 'string')
      return "";
    return appId.toLowerCase().trim();
  }

  // Helper function to check if an app is pinned
  function isAppPinned(appId) {
    if (!appId)
      return false;
    const pinnedApps = Settings.data.dock.pinnedApps || [];
    const normalizedId = normalizeAppId(appId);
    return pinnedApps.some(pinnedId => normalizeAppId(pinnedId) === normalizedId);
  }

  // Helper function to toggle app pin/unpin
  function toggleAppPin(appId) {
    if (!appId)
      return;

    const normalizedId = normalizeAppId(appId);
    let pinnedApps = (Settings.data.dock.pinnedApps || []).slice();

    const existingIndex = pinnedApps.findIndex(pinnedId => normalizeAppId(pinnedId) === normalizedId);
    const isPinned = existingIndex >= 0;

    if (isPinned) {
      pinnedApps.splice(existingIndex, 1);
    } else {
      pinnedApps.push(appId);
    }

    Settings.data.dock.pinnedApps = pinnedApps;
  }

  // Deferred via Qt.callLater to avoid synchronous ListModel mutations during
  // signal cascades. Qt.callLater deduplicates by function identity, so rapid
  // calls from multiple signal handlers coalesce into a single refresh.
  function scheduleRefresh() {
    if (!root.isDestroying)
      Qt.callLater(root.refreshWorkspaces);
  }

  Component.onCompleted: scheduleRefresh()

  Component.onDestruction: {
    root.isDestroying = true;
  }

  onScreenChanged: scheduleRefresh()
  onScreenNameChanged: scheduleRefresh()
  onHideUnoccupiedChanged: scheduleRefresh()
  onAppVisibleChanged: {
    if (appVisible) {
      scheduleRefresh();
    }
  }

  Connections {
    target: CompositorService
    function onWorkspacesChanged() {
      scheduleRefresh();
    }
    function onWindowListChanged() {
      if (appVisible || showLabelsOnlyWhenOccupied) {
        root.windowRevision++;
        scheduleRefresh();
      }
    }
    function onActiveWindowChanged() {
      if (appVisible) {
        root.windowRevision++;
        scheduleRefresh();
      }
    }
  }

  // Refresh icons when DesktopEntries becomes available
  Connections {
    target: DesktopEntries.applications
    function onValuesChanged() {
      root.iconRevision++;
    }
  }

  function refreshWorkspaces() {
    var targetList = [];
    var focusedOutput = null;
    if (followFocusedScreen) {
      for (var i = 0; i < CompositorService.workspaces.count; i++) {
        const ws = CompositorService.workspaces.get(i);
        if (ws.isFocused)
          focusedOutput = ws.output.toLowerCase();
      }
    }

    if (screen !== null) {
      const screenName = screen.name.toLowerCase();
      for (var i = 0; i < CompositorService.workspaces.count; i++) {
        const ws = CompositorService.workspaces.get(i);
        // For global workspaces (e.g., LabWC), show all workspaces on all screens
        const matchesScreen = CompositorService.globalWorkspaces || (followFocusedScreen && ws.output.toLowerCase() == focusedOutput) || (!followFocusedScreen && ws.output.toLowerCase() == screenName);

        if (!matchesScreen)
          continue;
        if (hideUnoccupied && !ws.isOccupied && !ws.isFocused)
          continue;

        // Create a plain JS object for the workspace data
        var workspaceData = {
          id: ws.id,
          idx: ws.idx,
          name: ws.name,
          output: ws.output,
          isFocused: ws.isFocused,
          isActive: ws.isActive,
          isUrgent: ws.isUrgent,
          isOccupied: ws.isOccupied
        };

        if (ws.handle !== null && ws.handle !== undefined) {
          workspaceData.handle = ws.handle;
        }

        // Windows are fetched live via liveWindows property in grouped mode
        // to avoid Qt 6.9 ListModel nested array serialization issues

        targetList.push(workspaceData);
      }
    }

    // In-place update to preserve delegates for animations
    var i = 0;
    while (i < localWorkspaces.count || i < targetList.length) {
      if (i < localWorkspaces.count && i < targetList.length) {
        var existing = localWorkspaces.get(i);
        var target = targetList[i];
        if (existing.id === target.id) {
          // Use set() to update all properties, including arrays like 'windows'
          // This is more reliable than repeated setProperty calls for complex types
          localWorkspaces.set(i, target);
          i++;
        } else {
          // ID mismatch, remove existing and re-evaluate this index
          localWorkspaces.remove(i);
        }
      } else if (i < localWorkspaces.count) {
        // Excess items in local, remove them
        localWorkspaces.remove(i);
      } else {
        // More items in target, append them
        localWorkspaces.append(targetList[i]);
        i++;
      }
    }

    updateWorkspaceFocus();
  }

  function triggerUnifiedWave() {
    effectColor = root.pluginApi.theme.mPrimary;
    masterAnimation.restart();
  }

  function updateWorkspaceFocus() {
    for (var i = 0; i < localWorkspaces.count; i++) {
      const ws = localWorkspaces.get(i);
      if (ws.isFocused === true) {
        if (root.lastFocusedWorkspaceId !== null && root.lastFocusedWorkspaceId !== ws.id) {
          root.triggerUnifiedWave();
        }
        root.lastFocusedWorkspaceId = ws.id;
        root.workspaceChanged(ws.id, root.pluginApi.theme.mPrimary);
        return;
      }
    }
    root.lastFocusedWorkspaceId = null;
  }

  SequentialAnimation {
    id: masterAnimation
    PropertyAction {
      target: root
      property: "effectsActive"
      value: true
    }
    NumberAnimation {
      target: root
      property: "masterProgress"
      from: 0.0
      to: 1.0
      duration: root.pluginApi.theme.animationSlow * 2
      easing.type: Easing.OutQuint
    }
    PropertyAction {
      target: root
      property: "effectsActive"
      value: false
    }
    PropertyAction {
      target: root
      property: "masterProgress"
      value: 0.0
    }
  }

  Rectangle {
    id: workspaceBackground
    visible: !appVisible
    width: isVertical ? capsuleHeight : parent.width
    height: isVertical ? parent.height : capsuleHeight
    radius: root.pluginApi.theme.radiusM
    color: root.pluginApi.theme.capsuleColor
    border.color: root.pluginApi.theme.capsuleBorderColor
    border.width: root.layout?.capsuleBorderWidth ?? 0

    x: isVertical ? root.pluginApi.theme.pixelAlignCenter(parent.width, width) : 0
    y: isVertical ? 0 : root.pluginApi.theme.pixelAlignCenter(parent.height, height)

    MouseArea {
      anchors.fill: parent
      acceptedButtons: Qt.RightButton
      onClicked: mouse => {
        if (mouse.button === Qt.RightButton) {
          root.pluginApi?.showContextMenu(workspaceBackground, []);
        }
      }
    }
  }

  // Debounce timer for wheel interactions
  Timer {
    id: wheelDebounce
    interval: 150
    repeat: false
    onTriggered: {
      root.wheelCooldown = false;
      root.wheelAccumulatedDelta = 0;
    }
  }

  // Scroll to switch workspaces
  WheelHandler {
    id: wheelHandler
    target: root
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
    enabled: root.enableScrollWheel
    onWheel: function (event) {
      if (root.wheelCooldown)
        return;
      // Prefer vertical delta, fall back to horizontal if needed
      var dy = event.angleDelta.y;
      var dx = event.angleDelta.x;
      var useDy = Math.abs(dy) >= Math.abs(dx);
      var delta = useDy ? dy : dx;
      // One notch is typically 120
      root.wheelAccumulatedDelta += delta;
      var step = 120;
      if (Math.abs(root.wheelAccumulatedDelta) >= step) {
        var direction = root.wheelAccumulatedDelta > 0 ? -1 : 1;
        if (root.reverseScroll)
          direction *= -1;
        // For vertical layout, natural mapping: wheel up -> previous, down -> next (already handled by sign)
        // For horizontal layout, same mapping using vertical wheel
        root.switchByOffset(direction);
        root.wheelCooldown = true;
        wheelDebounce.restart();
        root.wheelAccumulatedDelta = 0;
        event.accepted = true;
      }
    }
  }

  // Horizontal layout for top/bottom bars
  Row {
    id: pillRow
    spacing: spacingBetweenPills
    x: horizontalPadding
    y: 0
    visible: !isVertical && !appVisible
    scale: visible ? 1.0 : 0.8
    Behavior on scale {
      NumberAnimation {
        duration: root.pluginApi.theme.animationFast
        easing.type: Easing.OutBack
        easing.overshoot: 1.2
      }
    }

    Repeater {
      id: workspaceRepeaterHorizontal
      model: localWorkspaces
      delegate: WorkspacePill {
        required property var model
        workspace: model
        isVertical: false
        baseDimensionRatio: root.baseDimensionRatio
        capsuleHeight: root.capsuleHeight
        barHeight: root.barHeight
        labelMode: root.labelMode
        fontWeight: root.fontWeight
        characterCount: root.characterCount
        textRatio: root.textRatio
        showLabelsOnlyWhenOccupied: root.showLabelsOnlyWhenOccupied
        focusedColor: root.focusedColor
        occupiedColor: root.occupiedColor
        emptyColor: root.emptyColor
        masterProgress: root.masterProgress
        effectsActive: root.effectsActive
        effectColor: root.effectColor
        getWorkspaceWidth: root.getWorkspaceWidth
        getWorkspaceHeight: root.getWorkspaceHeight
      }
    }
  }

  // Vertical layout for left/right bars
  Column {
    id: pillColumn
    spacing: spacingBetweenPills
    x: 0
    y: horizontalPadding
    visible: isVertical && !appVisible
    scale: visible ? 1.0 : 0.8
    Behavior on scale {
      NumberAnimation {
        duration: root.pluginApi.theme.animationFast
        easing.type: Easing.OutBack
        easing.overshoot: 1.2
      }
    }

    Repeater {
      id: workspaceRepeaterVertical
      model: localWorkspaces
      delegate: WorkspacePill {
        required property var model
        workspace: model
        isVertical: true
        baseDimensionRatio: root.baseDimensionRatio
        capsuleHeight: root.capsuleHeight
        barHeight: root.barHeight
        labelMode: root.labelMode
        fontWeight: root.fontWeight
        characterCount: root.characterCount
        textRatio: root.textRatio
        showLabelsOnlyWhenOccupied: root.showLabelsOnlyWhenOccupied
        focusedColor: root.focusedColor
        occupiedColor: root.occupiedColor
        emptyColor: root.emptyColor
        masterProgress: root.masterProgress
        effectsActive: root.effectsActive
        effectColor: root.effectColor
        getWorkspaceWidth: root.getWorkspaceWidth
        getWorkspaceHeight: root.getWorkspaceHeight
      }
    }
  }

  // ========================================
  // Grouped mode (appVisible = true)
  // ========================================
  Component {
    id: groupedWorkspaceDelegate

    Rectangle {
      id: groupedContainer

      required property var model
      property var workspaceModel: model
      // Fetch windows directly from service to avoid Qt 6.9 ListModel nested array issues
      property var liveWindows: []
      property bool hasWindows: liveWindows.length > 0

      function updateWindows() {
        var wsId = workspaceModel?.id;
        if (wsId !== undefined && wsId !== null) {
          liveWindows = CompositorService.getWindowsForWorkspace(wsId);
        } else {
          liveWindows = [];
        }
      }

      // Deferred to avoid re-entrant incubation: when localWorkspaces.append()
      Component.onCompleted: Qt.callLater(updateWindows)
      onWorkspaceModelChanged: Qt.callLater(updateWindows)

      Connections {
        target: root
        function onWindowRevisionChanged() {
          Qt.callLater(groupedContainer.updateWindows);
        }
      }

      HoverHandler {
        id: groupHoverHandler
      }

      width: root.pluginApi.theme.toOdd((hasWindows ? groupedIconsFlow.implicitWidth : root.iconSize) + (root.isVertical ? (root.baseItemSize - root.iconSize + root.pluginApi.theme.marginXS) : root.pluginApi.theme.marginXL))
      height: root.pluginApi.theme.toOdd((hasWindows ? groupedIconsFlow.implicitHeight : root.iconSize) + (root.isVertical ? root.pluginApi.theme.marginL : (root.baseItemSize - root.iconSize + root.pluginApi.theme.marginXS)))
      color: root.pluginApi.theme.capsuleColor
      radius: root.pluginApi.theme.radiusS
      border.color: (root.layout?.showOutline ?? false) ? root.pluginApi.theme.capsuleBorderColor : Qt.alpha((workspaceModel.isFocused ? root.pluginApi.theme.mPrimary : (groupHoverHandler.hovered ? root.pluginApi.theme.mHover : root.pluginApi.theme.mOutline)), root.groupedBorderOpacity)
      border.width: root.pluginApi.theme.borderS

      Behavior on width {
        NumberAnimation {
          duration: root.pluginApi.theme.animationFast
          easing.type: Easing.OutCubic
        }
      }
      Behavior on height {
        NumberAnimation {
          duration: root.pluginApi.theme.animationFast
          easing.type: Easing.OutCubic
        }
      }

      MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        enabled: true
        cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        preventStealing: true
        onPressed: mouse => {
          if (mouse.button === Qt.LeftButton) {
            CompositorService.switchToWorkspace(groupedContainer.workspaceModel);
          }
        }
        onReleased: mouse => {
          if (mouse.button === Qt.RightButton) {
            mouse.accepted = true;
            root.openGroupedContextMenu(groupedContainer);
          }
        }
      }

      Flow {
        id: groupedIconsFlow

        x: root.pluginApi.theme.pixelAlignCenter(parent.width, width)
        y: root.pluginApi.theme.pixelAlignCenter(parent.height, height)
        spacing: 2
        flow: root.isVertical ? Flow.TopToBottom : Flow.LeftToRight

        Repeater {
          model: groupedContainer.liveWindows

          delegate: Item {
            id: groupedTaskbarItem

            required property var modelData
            readonly property string presentationIdentity: root.windowAnchorKey(modelData)
            readonly property bool isFocused: modelData?.isFocused ?? false

            width: root.iconSize
            height: root.iconSize

            HoverHandler {
              id: windowHoverHandler
            }

            AtmoAppIcon {
              id: groupedAppIcon

              width: parent.width
              height: parent.height

              name: ThemeIcons.iconNameForAppId(modelData?.appId?.toLowerCase())
              smooth: true
              opacity: groupedTaskbarItem.isFocused ? root.pluginApi.theme.opacityFull : unfocusedIconsOpacity
              layer.enabled: root.colorizeIcons && !groupedTaskbarItem.isFocused

              Rectangle {
                id: groupedFocusIndicator
                visible: groupedTaskbarItem.isFocused || windowHoverHandler.hovered
                anchors.bottomMargin: -2
                anchors.bottom: parent.bottom
                anchors.horizontalCenter: parent.horizontalCenter
                width: root.pluginApi.theme.toOdd(root.iconSize * 0.25)
                height: 4
                color: groupedTaskbarItem.isFocused ? root.pluginApi.theme.mPrimary : root.pluginApi.theme.mHover
                radius: Math.min(root.pluginApi.theme.radiusXXS, width / 2)
              }

              layer.effect: ShaderEffect {
                property color targetColor: Settings.data.colorSchemes.darkMode ? root.pluginApi.theme.mOnSurface : root.pluginApi.theme.mSurfaceVariant
                property real colorizeMode: 0
                fragmentShader: Qt.resolvedUrl(Quickshell.shellDir + "/Shaders/qsb/appicon_colorize.frag.qsb")
              }
            }

            MouseArea {
              anchors.fill: parent
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              acceptedButtons: Qt.LeftButton | Qt.RightButton
              preventStealing: true

              onPressed: mouse => {
                if (mouse.button === Qt.LeftButton && modelData) {
                  CompositorService.focusWindow(modelData);
                }
              }

              onReleased: mouse => {
                if (mouse.button === Qt.RightButton && modelData) {
                  mouse.accepted = true;
                  root.pluginApi?.hideTooltip(groupedTaskbarItem);
                  root.openGroupedContextMenu(groupedTaskbarItem, modelData.id || modelData.address, modelData.appId);
                }
              }
              onEntered: {
                if (!modelData)
                  return;
                root.pluginApi?.showTooltip(groupedTaskbarItem, modelData.title || modelData.appId || "Unknown app.");
              }
              onExited: {
                root.pluginApi?.hideTooltip(groupedTaskbarItem);
              }
            }
          }
        }
      }

      Item {
        id: groupedWorkspaceNumberContainer

        visible: root.labelMode !== "none" && root.showBadge && (!root.showLabelsOnlyWhenOccupied || groupedContainer.hasWindows || groupedContainer.workspaceModel.isFocused)

        anchors {
          left: parent.left
          top: parent.top
          leftMargin: -root.pluginApi.theme.fontSizeXS * 0.55
          topMargin: -root.pluginApi.theme.fontSizeXS * 0.25
        }

        width: Math.max(groupedWorkspaceNumber.implicitWidth + root.pluginApi.theme.margin2XS, root.pluginApi.theme.fontSizeXXS * 2)
        height: Math.max(groupedWorkspaceNumber.implicitHeight + root.pluginApi.theme.marginXS, root.pluginApi.theme.fontSizeXXS * 2)

        Rectangle {
          id: groupedWorkspaceNumberBackground

          anchors.fill: parent
          radius: Math.min(root.pluginApi.theme.radiusL, width / 2)

          color: {
            if (groupedContainer.workspaceModel.isFocused)
              return root.pluginApi.theme.resolveColorKey(root.focusedColor);
            if (groupedContainer.workspaceModel.isUrgent)
              return root.pluginApi.theme.mError;
            if (groupedContainer.hasWindows)
              return root.pluginApi.theme.resolveColorKey(root.occupiedColor);

            return root.pluginApi.theme.resolveColorKey(root.emptyColor);
          }

          scale: groupedContainer.workspaceModel.isActive ? 1.0 : 0.8

          Behavior on scale {
            NumberAnimation {
              duration: root.pluginApi.theme.animationNormal
              easing.type: Easing.OutBack
            }
          }

          Behavior on color {
            enabled: !root.pluginApi.theme.isTransitioning
            ColorAnimation {
              duration: root.pluginApi.theme.animationFast
              easing.type: Easing.InOutCubic
            }
          }
        }

        // Burst effect overlay for focused workspace number
        Rectangle {
          id: groupedWorkspaceNumberBurst
          anchors.centerIn: groupedWorkspaceNumberContainer
          width: groupedWorkspaceNumberContainer.width + 12 * root.masterProgress
          height: groupedWorkspaceNumberContainer.height + 12 * root.masterProgress
          radius: width / 2
          color: "transparent"
          border.color: root.effectColor
          border.width: Math.max(1, Math.round((2 + 4 * (1.0 - root.masterProgress))))
          opacity: root.effectsActive && groupedContainer.workspaceModel.isFocused ? (1.0 - root.masterProgress) * 0.7 : 0
          visible: root.effectsActive && groupedContainer.workspaceModel.isFocused
          z: 1
        }

        NText {
          id: groupedWorkspaceNumber

          anchors.centerIn: parent

          text: {
            if (groupedContainer.workspaceModel.name && groupedContainer.workspaceModel.name.length > 0) {
              if (root.labelMode === "name") {
                return groupedContainer.workspaceModel.name.substring(0, root.characterCount);
              }
              if (root.labelMode === "index+name") {
                return (groupedContainer.workspaceModel.idx.toString() + groupedContainer.workspaceModel.name.substring(0, 1));
              }
            }
            return groupedContainer.workspaceModel.idx.toString();
          }

          family: Settings.data.ui.fontFixed
          font {
            pointSize: barFontSize * 0.75
            weight: fontWeight
            capitalization: Font.AllUppercase
          }
          applyUiScale: false

          color: {
            if (groupedContainer.workspaceModel.isFocused)
              return root.pluginApi.theme.resolveOnColorKey(root.focusedColor);
            if (groupedContainer.workspaceModel.isUrgent)
              return root.pluginApi.theme.mOnError;
            if (groupedContainer.hasWindows)
              return root.pluginApi.theme.resolveOnColorKey(root.occupiedColor);

            return root.pluginApi.theme.resolveOnColorKey(root.emptyColor);
          }

          Behavior on opacity {
            NumberAnimation {
              duration: root.pluginApi.theme.animationFast
              easing.type: Easing.InOutCubic
            }
          }
        }

        Behavior on opacity {
          NumberAnimation {
            duration: root.pluginApi.theme.animationFast
            easing.type: Easing.InOutCubic
          }
        }
      }
    }
  }

  Flow {
    id: groupedGrid
    visible: appVisible
    scale: visible ? 1.0 : 0.8
    Behavior on scale {
      NumberAnimation {
        duration: root.pluginApi.theme.animationFast
        easing.type: Easing.OutCubic
        easing.overshoot: 1.2
      }
    }

    x: root.isVertical ? root.pluginApi.theme.pixelAlignCenter(parent.width, width) : Math.round(horizontalPadding * root.hasLabel)
    y: root.isVertical ? Math.round(horizontalPadding * 0.4 * root.hasLabel) : root.pluginApi.theme.pixelAlignCenter(parent.height, height)

    spacing: root.pluginApi.theme.marginS
    flow: root.isVertical ? Flow.TopToBottom : Flow.LeftToRight

    Repeater {
      model: appVisible ? localWorkspaces : null
      delegate: groupedWorkspaceDelegate
    }
  }

  function openGroupedContextMenu(item, windowId, appId) {
    // Capture the clicked identity and the desktop actions with the row snapshot.
    const desktopActions = [];
    root.pluginApi?.showContextMenu(root, () => {
      if (!windowId)
        return [];
      const pinned = root.isAppPinned(appId);
      const rows = [
              {
                id: "focus",
                label: I18n.tr("common.focus"),
                action: "focus"
              },
              {
                id: "pin",
                label: I18n.tr(pinned ? "common.unpin" : "common.pin"),
                icon: pinned ? "pinned-off" : "pin"
              },
              {
                id: "close",
                label: I18n.tr("common.close"),
                action: "close"
              }
            ];
      if (appId && DesktopEntries.byId) {
        const entry = DesktopEntries.heuristicLookup ? DesktopEntries.heuristicLookup(appId) : DesktopEntries.byId(appId);
        for (const action of entry?.actions ?? []) {
          rows.push({
                      id: desktopActions.length,
                      label: action.name,
                      action: "desktop-action-" + action.name
                    });
          desktopActions.push(action);
        }
      }
      return rows;
    }, action => {
      if (action === "focus" || action === "close") {
        const window = root.getWindowById(windowId);
        if (window) {
          if (action === "focus")
            CompositorService.focusWindow(window);
          else
            CompositorService.closeWindow(window);
        }
      } else if (action === "pin" && appId) {
        root.toggleAppPin(appId);
      } else if (typeof action === "number") {
        const desktopAction = desktopActions[action];
        if (desktopAction?.command?.length)
          Quickshell.execDetached(desktopAction.command);
        else
          desktopAction?.execute?.();
      }
    }, {
      anchor: item
    });
  }
}
