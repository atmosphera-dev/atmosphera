import QtQuick
import Quickshell
import qs.Commons

PopupWindow {
  id: root

  property string text: ""
  property var rows: null // Array of arrays for grid mode: [["col1", "col2"], ["row2col1", "row2col2"]]
  property bool isGridMode: rows !== null && Array.isArray(rows) && rows.length > 0
  property int columnCount: isGridMode && rows.length > 0 ? rows[0].length : 0
  property string direction: "auto" // "auto", "left", "right", "top", "bottom"
  property int margin: Style.marginXS // distance from target
  property int padding: Style.marginM
  property int gridPaddingVertical: Style.marginXS // extra vertical padding for grid mode
  property int delay: 0
  property int hideDelay: 0
  property int maxWidth: 340

  property int animationDuration: Style.animationFast
  property real animationScale: 0.85

  // Internal properties
  property Item targetItem: null
  onTargetItemChanged: if (!targetItem)
                         hideImmediately()
  property real anchorX: 0
  property real anchorY: 0
  property string _placementDirection: ""
  property bool isPositioned: false
  property bool animatingOut: true
  property bool retiring: false
  property int screenWidth: 1920
  property int screenHeight: 1080
  property int screenX: 0
  property int screenY: 0
  property ShellScreen hostScreen: null
  property rect hostBounds: Qt.rect(0, 0, 0, 0)

  visible: false
  color: "transparent"
  // Tooltips are display-only; pointer input belongs to the content below.
  mask: Region {}

  anchor.item: targetItem
  anchor.rect.x: anchorX
  anchor.rect.y: anchorY

  // Timer for showing tooltip after delay
  Timer {
    id: showTimer
    interval: root.delay
    repeat: false
    onTriggered: {
      root.positionAndShow();
    }
  }

  // Timer for hiding tooltip after delay
  Timer {
    id: hideTimer
    interval: root.hideDelay
    repeat: false
    onTriggered: {
      root.startHideAnimation();
    }
  }

  // Show animation
  ParallelAnimation {
    id: showAnimation
    property real fromOpacity: 0.0
    property real fromScale: root.animationScale

    PropertyAnimation {
      target: tooltipContainer
      property: "opacity"
      from: showAnimation.fromOpacity
      to: 1.0
      duration: root.animationDuration
      easing.type: Easing.OutCubic
    }

    PropertyAnimation {
      target: tooltipContainer
      property: "scale"
      from: showAnimation.fromScale
      to: 1.0
      duration: root.animationDuration
      easing.type: Easing.OutBack
      easing.overshoot: 1.2
    }
  }

  // Hide animation
  ParallelAnimation {
    id: hideAnimation

    PropertyAnimation {
      target: tooltipContainer
      property: "opacity"
      from: 1.0
      to: 0.0
      duration: root.animationDuration * 0.75 // Slightly faster hide
      easing.type: Easing.InCubic
    }

    PropertyAnimation {
      target: tooltipContainer
      property: "scale"
      from: 1.0
      to: root.animationScale
      duration: root.animationDuration * 0.75
      easing.type: Easing.InCubic
    }

    onFinished: {
      if (root.animatingOut)
        root.completeHide();
    }
  }

  // Function to show tooltip (content can be string or array of arrays for grid mode)
  function show(target, content, customDirection, showDelay, fontFamily) {
    if (retiring || !target || !content || content === "" || (Array.isArray(content) && content.length === 0))
      return;

    root.delay = showDelay;

    // Stop any running timers and animations
    hideTimer.stop();
    showTimer.stop();
    hideAnimation.stop();
    animatingOut = false;

    // If we're already showing for a different target, hide immediately
    if (visible && targetItem !== target) {
      hideImmediately();
    }

    setContent(content);

    targetItem = target;

    // Find the correct screen dimensions based on target's global position
    // Respect all screens positionning
    const targetGlobal = target.mapToGlobal(target.width / 2, target.height / 2);
    let foundScreen = false;
    const screens = hostScreen ? [hostScreen] : Quickshell.screens;
    for (let i = 0; i < screens.length; i++) {
      const s = screens[i];
      if (hostScreen || (targetGlobal.x >= s.x && targetGlobal.x < s.x + s.width && targetGlobal.y >= s.y && targetGlobal.y < s.y + s.height)) {
        screenWidth = s.width;
        screenHeight = s.height;
        screenX = s.x;
        screenY = s.y;
        foundScreen = true;
        break;
      }
    }
    if (!foundScreen) {
      Logger.w("Tooltip", "No screen found for target position!");
    }

    // Initialize animation state (hidden)
    tooltipContainer.opacity = 0.0;
    tooltipContainer.scale = root.animationScale;

    // Start show timer (will position and then make visible)
    showTimer.start();

    if (customDirection !== undefined) {
      direction = customDirection;
    } else {
      direction = "auto";
    }

    tooltipContainer.family = fontFamily ? fontFamily : Settings.data.ui.fontDefault;
  }

  // Content is text, or an array of rows for grid mode
  function setContent(content: var): void {
    if (Array.isArray(content)) {
      rows = content;
      text = "";
    } else {
      // Convert \n to <br> for RichText format
      text = content.replace(/\n/g, '<br>');
      rows = null;
    }
  }

  // Animate to fully shown from the current opacity and scale
  function startShowAnimation(): void {
    showAnimation.fromOpacity = tooltipContainer.opacity;
    showAnimation.fromScale = tooltipContainer.scale;
    showAnimation.start();
  }

  // Show this tooltip's target again: withdraw a hide that hasn't finished and
  // take the new content. Unlike updateContent, this asks for it to be visible.
  // Returns false when there is nothing left to renew.
  function renewReveal(content: var): bool {
    if (retiring || !targetItem || (!visible && !showTimer.running))
      return false;
    hideTimer.stop();
    hideAnimation.stop();
    const closing = animatingOut;
    animatingOut = false;
    setContent(content);
    if (visible) {
      if (closing)
        startShowAnimation();
      Qt.callLater(updateContentDeferred);
    }
    return true;
  }

  function _layoutTooltip(chooseDirection) {
    const tipWidth = tooltipContainer.implicitWidth;
    const tipHeight = tooltipContainer.implicitHeight;
    root.implicitWidth = tipWidth;
    root.implicitHeight = tipHeight;

    // Get target's global position and convert to screen-relative
    var targetGlobalAbs = targetItem.mapToGlobal(0, 0);
    const bounds = hostBounds.width > 0 && hostBounds.height > 0 ? hostBounds : Qt.rect(0, 0, screenWidth, screenHeight);
    var targetGlobal = {
      "x": targetGlobalAbs.x - screenX - bounds.x,
      "y": targetGlobalAbs.y - screenY - bounds.y
    };
    const targetWidth = targetItem.width;
    const targetHeight = targetItem.height;

    var newAnchorX = 0;
    var newAnchorY = 0;

    if (chooseDirection && direction === "auto") {
      // Calculate available space in each direction (screen-relative)
      const spaceLeft = targetGlobal.x;
      const spaceRight = bounds.width - (targetGlobal.x + targetWidth);
      const spaceTop = targetGlobal.y;
      const spaceBottom = bounds.height - (targetGlobal.y + targetHeight);

      // Try positions in order of available space
      const positions = [
              {
                "dir": "bottom",
                "space": spaceBottom,
                "fits": spaceBottom >= tipHeight + margin
              },
              {
                "dir": "top",
                "space": spaceTop,
                "fits": spaceTop >= tipHeight + margin
              },
              {
                "dir": "right",
                "space": spaceRight,
                "fits": spaceRight >= tipWidth + margin
              },
              {
                "dir": "left",
                "space": spaceLeft,
                "fits": spaceLeft >= tipWidth + margin
              }
            ];

      // Find first position that fits
      var selectedPosition = null;
      for (var i = 0; i < positions.length; i++) {
        if (positions[i].fits) {
          selectedPosition = positions[i];
          break;
        }
      }

      // If none fit perfectly
      if (!selectedPosition) {
        // Sort by available space and use position with most space
        positions.sort(function (a, b) {
          return b.space - a.space;
        });
        selectedPosition = positions[0];
      }

      _placementDirection = selectedPosition.dir;
    } else if (chooseDirection) {
      _placementDirection = direction;
    }

    const effectiveDirection = _placementDirection;
    switch (effectiveDirection) {
    case "left":
      newAnchorX = -tipWidth - margin;
      newAnchorY = (targetHeight - tipHeight) / 2;
      break;
    case "right":
      newAnchorX = targetWidth + margin;
      newAnchorY = (targetHeight - tipHeight) / 2;
      break;
    case "top":
      newAnchorX = (targetWidth - tipWidth) / 2;
      newAnchorY = -tipHeight - margin;
      break;
    case "bottom":
      newAnchorX = (targetWidth - tipWidth) / 2;
      newAnchorY = targetHeight + margin;
      break;
    }

    // Adjust horizontal position to keep tooltip on screen.
    // For top/bottom tooltips, always adjust horizontally (they don't overlap horizontally).
    // For left/right tooltips, check for overlap before adjusting to avoid landing on the target.
    const globalX = targetGlobal.x + newAnchorX;
    const isHorizontalTooltip = (effectiveDirection === "top" || effectiveDirection === "bottom");

    if (globalX < 0) {
      const adjustedX = -targetGlobal.x + margin;
      if (isHorizontalTooltip) {
        newAnchorX = adjustedX;
      } else {
        const wouldOverlap = adjustedX < targetWidth && adjustedX + tipWidth > 0;
        if (!wouldOverlap)
          newAnchorX = adjustedX;
      }
    } else if (globalX + tipWidth > bounds.width) {
      const adjustedX = bounds.width - targetGlobal.x - tipWidth - margin;
      if (isHorizontalTooltip) {
        newAnchorX = adjustedX;
      } else {
        const wouldOverlap = adjustedX < targetWidth && adjustedX + tipWidth > 0;
        if (!wouldOverlap)
          newAnchorX = adjustedX;
      }
    }

    // Adjust vertical position to keep tooltip on screen.
    // For left/right tooltips, always adjust vertically (they don't overlap vertically).
    // For top/bottom tooltips, check for overlap before adjusting to avoid landing on the target.
    const globalY = targetGlobal.y + newAnchorY;
    const isVerticalTooltip = (effectiveDirection === "left" || effectiveDirection === "right");

    if (globalY < 0) {
      const adjustedY = -targetGlobal.y + margin;
      if (isVerticalTooltip) {
        newAnchorY = adjustedY;
      } else {
        const wouldOverlap = adjustedY < targetHeight && adjustedY + tipHeight > 0;
        if (!wouldOverlap)
          newAnchorY = adjustedY;
      }
    } else if (globalY + tipHeight > bounds.height) {
      const adjustedY = bounds.height - targetGlobal.y - tipHeight - margin;
      if (isVerticalTooltip) {
        newAnchorY = adjustedY;
      } else {
        const wouldOverlap = adjustedY < targetHeight && adjustedY + tipHeight > 0;
        if (!wouldOverlap)
          newAnchorY = adjustedY;
      }
    }

    // Apply position first (before making visible)
    // Use floor for negative values to push tooltip away from target
    anchorX = newAnchorX < 0 ? Math.floor(newAnchorX) : Math.round(newAnchorX);
    anchorY = newAnchorY < 0 ? Math.floor(newAnchorY) : Math.round(newAnchorY);
  }

  function positionAndShow() {
    if (retiring || !targetItem || !targetItem.parent)
      return;

    _layoutTooltip(true);
    isPositioned = true;

    // Now make visible and start animation
    root.visible = true;
    startShowAnimation();
  }

  // Function to hide tooltip
  function hide() {
    // Stop show timer if it's running
    showTimer.stop();

    // Stop hide timer if it's running
    hideTimer.stop();

    if (hideDelay > 0 && visible && !animatingOut) {
      hideTimer.start();
    } else {
      startHideAnimation();
    }
  }

  function startHideAnimation() {
    if (!visible || animatingOut)
      return;
    animatingOut = true;
    showAnimation.stop(); // Stop show animation if running
    hideAnimation.start();
  }

  function completeHide() {
    visible = false;
    animatingOut = false;
    text = "";
    rows = null;
    isPositioned = false;
    tooltipContainer.opacity = 1.0;
    tooltipContainer.scale = 1.0;
  }

  // Quick hide without delay or animation
  function hideImmediately() {
    showTimer.stop();
    hideTimer.stop();
    showAnimation.stop();
    hideAnimation.stop();
    animatingOut = false;
    completeHide();
  }
  function retire() {
    if (retiring)
      return;
    retiring = true;
    hideImmediately();
    // QML's destroy() queues deletion itself; no closure may retain this object
    // until an unrelated future event after its anchor has destroyed it.
    destroy();
  }

  // Update content function (supports both text and rows)
  function updateContent(newContent) {
    if (!retiring && (visible || hostScreen) && targetItem) {
      setContent(newContent);

      // Defer dimension recalculation to allow GridLayout to update
      Qt.callLater(updateContentDeferred);
    }
  }

  function updateContentDeferred() {
    if (retiring || !visible || !targetItem) {
      return;
    }
    _layoutTooltip(false);

    // Force anchor update
    Qt.callLater(() => {
      if (root.anchor && root.visible) {
        root.anchor.updateAnchor();
      }
    });
  }

  // Backward compatibility alias
  function updateText(newText) {
    updateContent(newText);
  }

  // Reset function to clean up state
  function reset() {
    // Stop all timers and animations
    showTimer.stop();
    hideTimer.stop();
    showAnimation.stop();
    hideAnimation.stop();

    // Clear all state
    visible = false;
    animatingOut = false;
    text = "";
    rows = null;
    isPositioned = false;

    // Reset to defaults
    direction = "auto";
    delay = 0;
    hideDelay = 0;

    // Reset container state
    tooltipContainer.opacity = 1.0;
    tooltipContainer.scale = 1.0;
  }

  TooltipContent {
    id: tooltipContainer
    anchors.fill: parent
    text: root.text
    rows: root.rows
    padding: root.padding
    gridPaddingVertical: root.gridPaddingVertical
    maxWidth: root.maxWidth
    transformOrigin: Item.Center
    onImplicitWidthChanged: Qt.callLater(root.updateContentDeferred)
    onImplicitHeightChanged: Qt.callLater(root.updateContentDeferred)
  }

  Component.onCompleted: {
    reset();
  }

  Component.onDestruction: {
    reset();
  }
}
