pragma Singleton

import QtQuick
import Quickshell
import "../Helpers/StyleMath.js" as StyleMath
import qs.Commons
import qs.Services.Power

Singleton {
  id: root

  readonly property var _general: Settings.presentationSection("general")
  readonly property var _bar: Settings.presentationSection("bar")
  readonly property var _dock: Settings.presentationSection("dock")
  readonly property var _ui: Settings.presentationSection("ui")
  readonly property var _sessionMenu: Settings.presentationSection("sessionMenu")

  // Font size
  readonly property real fontSizeXXS: 8
  readonly property real fontSizeXS: 9
  readonly property real fontSizeS: 10
  readonly property real fontSizeM: 11
  readonly property real fontSizeL: 13
  readonly property real fontSizeXL: 16
  readonly property real fontSizeXXL: 18
  readonly property real fontSizeXXXL: 24

  // Font weight
  readonly property int fontWeightRegular: 400
  readonly property int fontWeightMedium: 500
  readonly property int fontWeightSemiBold: 600
  readonly property int fontWeightBold: 700

  // Container Radii: major layout sections (sidebars, cards, content panels)
  readonly property int radiusXXXS: Math.round(3 * _general.radiusRatio)
  readonly property int radiusXXS: Math.round(4 * _general.radiusRatio)
  readonly property int radiusXS: Math.round(8 * _general.radiusRatio)
  readonly property int radiusS: Math.round(12 * _general.radiusRatio)
  readonly property int radiusM: Math.round(16 * _general.radiusRatio)
  readonly property int radiusL: Math.round(20 * _general.radiusRatio)

  // Input radii: interactive elements (buttons, toggles, text fields)
  readonly property int iRadiusXXXS: Math.round(3 * _general.iRadiusRatio)
  readonly property int iRadiusXXS: Math.round(4 * _general.iRadiusRatio)
  readonly property int iRadiusXS: Math.round(8 * _general.iRadiusRatio)
  readonly property int iRadiusS: Math.round(12 * _general.iRadiusRatio)
  readonly property int iRadiusM: Math.round(16 * _general.iRadiusRatio)
  readonly property int iRadiusL: Math.round(20 * _general.iRadiusRatio)

  readonly property int screenRadius: Math.round(20 * _general.screenRadiusRatio)

  // Border
  readonly property int borderS: Math.max(1, Math.round(1 * uiScaleRatio))
  readonly property int borderM: Math.max(1, Math.round(2 * uiScaleRatio))
  readonly property int borderL: Math.max(1, Math.round(3 * uiScaleRatio))

  // Margins (for margins and spacing)
  readonly property int marginXXXS: Math.round(1 * uiScaleRatio)
  readonly property int marginXXS: Math.round(2 * uiScaleRatio)
  readonly property int marginXS: Math.round(4 * uiScaleRatio)
  readonly property int marginS: Math.round(6 * uiScaleRatio)
  readonly property int marginM: Math.round(9 * uiScaleRatio)
  readonly property int marginL: Math.round(13 * uiScaleRatio)
  readonly property int marginXL: Math.round(18 * uiScaleRatio)
  readonly property int marginXXL: Math.round(24 * uiScaleRatio)

  // Double margins, for proper container sizing only (e.g. height: id.implicitHeight + Style.margin2M)
  readonly property int margin2XXXS: marginXXXS * 2
  readonly property int margin2XXS: marginXXS * 2
  readonly property int margin2XS: marginXS * 2
  readonly property int margin2S: marginS * 2
  readonly property int margin2M: marginM * 2
  readonly property int margin2L: marginL * 2
  readonly property int margin2XL: marginXL * 2

  // Opacity
  readonly property real opacityNone: 0.0
  readonly property real opacityLight: 0.25
  readonly property real opacityMedium: 0.5
  readonly property real opacityHeavy: 0.75
  readonly property real opacityAlmost: 0.95
  readonly property real opacityFull: 1.0

  readonly property real effectivePanelOpacity: PowerProfileService.atmospheraPerformanceMode ? 1.0 : AtmoColor.adaptiveOpacity(_ui.panelBackgroundOpacity)
  readonly property bool sidebarCard: _ui.settingsPanelSideBarCardStyle
  readonly property real effectiveBarOpacity: PowerProfileService.atmospheraPerformanceMode ? 1.0 : _bar.backgroundOpacity
  // What the bar's background is drawn with, in either of its modes.
  readonly property real barBackgroundOpacity: _bar.useSeparateOpacity ? effectiveBarOpacity : effectivePanelOpacity
  readonly property real dockBackgroundOpacity: _dock.useSeparateOpacity ? AtmoColor.adaptiveOpacity(_dock.backgroundOpacity) : barBackgroundOpacity

  readonly property real effectiveSessionMenuOpacity: _sessionMenu.useSharedOpacity ? effectivePanelOpacity : _sessionMenu.backgroundOpacity

  // Shadows
  readonly property real shadowOpacity: 0.85
  readonly property real shadowBlur: 1.0
  readonly property int shadowBlurMax: 22
  readonly property real shadowHorizontalOffset: _general.shadowOffsetX
  readonly property real shadowVerticalOffset: _general.shadowOffsetY

  // Animation duration (ms)
  readonly property int animationFaster: (_general.animationDisabled || PowerProfileService.atmospheraPerformanceMode) ? 0 : Math.round(75 / _general.animationSpeed)
  readonly property int animationFast: (_general.animationDisabled || PowerProfileService.atmospheraPerformanceMode) ? 0 : Math.round(150 / _general.animationSpeed)
  readonly property int animationNormal: (_general.animationDisabled || PowerProfileService.atmospheraPerformanceMode) ? 0 : Math.round(300 / _general.animationSpeed)
  readonly property int animationSlow: (_general.animationDisabled || PowerProfileService.atmospheraPerformanceMode) ? 0 : Math.round(450 / _general.animationSpeed)
  readonly property int animationSlowest: (_general.animationDisabled || PowerProfileService.atmospheraPerformanceMode) ? 0 : Math.round(750 / _general.animationSpeed)

  // Delays
  readonly property int tooltipDelay: 300
  readonly property int tooltipDelayLong: 1200
  readonly property int pillDelay: 500

  // Widgets base size
  readonly property real baseWidgetSize: 33
  readonly property real sliderWidth: 200

  readonly property real uiScaleRatio: _general.scaleRatio

  // Bar Height
  readonly property real barHeight: {
    let h;
    switch (_bar.density) {
    case "mini":
      h = (_bar.position === "left" || _bar.position === "right") ? 23 : 21;
      break;
    case "compact":
      h = (_bar.position === "left" || _bar.position === "right") ? 27 : 25;
      break;
    case "comfortable":
      h = (_bar.position === "left" || _bar.position === "right") ? 39 : 37;
      break;
    case "spacious":
      h = (_bar.position === "left" || _bar.position === "right") ? 49 : 47;
      break;
    default:
    case "default":
      h = (_bar.position === "left" || _bar.position === "right") ? 33 : 31;
    }
    return toOdd(h);
  }

  // Capsule Height
  // Note: capsule must always be smaller than barHeight to account for border rendering
  // Qt Quick Rectangle borders are drawn centered on edges (half inside, half outside)
  readonly property real capsuleHeight: {
    let h;
    switch (_bar.density) {
    case "mini":
      h = Math.round(barHeight * 0.90);
      break;
    case "compact":
      h = Math.round(barHeight * 0.85);
      break;
    case "comfortable":
      h = Math.round(barHeight * 0.75);
      break;
    case "spacious":
      h = Math.round(barHeight * 0.65);
      break;
    default:
      h = Math.round(barHeight * 0.82);
      break;
    }
    return toOdd(h);
  }

  // The base/default font size for all texts in the bar
  readonly property real _barBaseFontSize: Math.max(1, (Style.barHeight / Style.capsuleHeight) * Style.fontSizeXXS)
  readonly property real barFontSize: (_bar.position === "left" || _bar.position === "right") ? _barBaseFontSize * 0.9 * _bar.fontScale : _barBaseFontSize * _bar.fontScale

  readonly property color capsuleColor: _bar.showCapsule ? Qt.alpha(_bar.capsuleColorKey !== "none" ? AtmoColor.resolveColorKey(_bar.capsuleColorKey) : AtmoColor.mSurfaceVariant, _bar.capsuleOpacity) : "transparent"

  readonly property color capsuleBorderColor: _bar.showOutline ? AtmoColor.mPrimary : "transparent"
  readonly property int capsuleBorderWidth: _bar.showOutline ? Style.borderS : 0

  readonly property color boxBorderColor: _ui.boxBorderEnabled ? AtmoColor.mOutline : "transparent"

  // Pixel-perfect utility for centering content without subpixel positioning
  function pixelAlignCenter(containerSize, contentSize) {
    return StyleMath.pixelAlignCenter(containerSize, contentSize);
  }

  // Ensures a number is always odd (rounds down to nearest odd)
  function toOdd(n) {
    return StyleMath.toOdd(n);
  }

  // Ensures a number is always even (rounds down to nearest even)
  function toEven(n) {
    return Math.floor(n / 2) * 2;
  }

  // Get bar height for a specific density and orientation
  function getBarHeightForDensity(density, isVertical) {
    let h;
    switch (density) {
    case "mini":
      h = isVertical ? 23 : 21;
      break;
    case "compact":
      h = isVertical ? 27 : 25;
      break;
    case "comfortable":
      h = isVertical ? 39 : 37;
      break;
    case "spacious":
      h = isVertical ? 49 : 47;
      break;
    default:
    case "default":
      h = isVertical ? 33 : 31;
    }
    return toOdd(h);
  }

  // Get capsule height for a specific density and bar height
  function getCapsuleHeightForDensity(density, barHeight) {
    let h;
    switch (density) {
    case "mini":
      h = Math.round(barHeight * 0.90);
      break;
    case "compact":
      h = Math.round(barHeight * 0.85);
      break;
    case "comfortable":
      h = Math.round(barHeight * 0.75);
      break;
    case "spacious":
      h = Math.round(barHeight * 0.65);
      break;
    default:
      h = Math.round(barHeight * 0.82);
      break;
    }
    return toOdd(h);
  }

  // Get bar font size for a specific bar height, capsule height, and orientation
  function getBarFontSizeForDensity(barHeight, capsuleHeight, isVertical) {
    const baseFontSize = Math.max(1, (barHeight / capsuleHeight) * Style.fontSizeXXS);
    return isVertical ? baseFontSize * 0.9 * root._bar.fontScale : baseFontSize * root._bar.fontScale;
  }

  // Convenience functions for per-screen bar sizing
  function getBarHeightForScreen(screenName, edge) {
    var density = Settings.getBarDensityForScreen(screenName);
    var position = edge ?? Settings.getBarPositionForScreen(screenName);
    if (position === "none")
      return 0;
    var isVertical = position === "left" || position === "right";
    return getBarHeightForDensity(density, isVertical);
  }

  function getCapsuleHeightForScreen(screenName, edge) {
    var barHeight = getBarHeightForScreen(screenName, edge);
    var density = Settings.getBarDensityForScreen(screenName);
    return getCapsuleHeightForDensity(density, barHeight);
  }

  function getBarFontSizeForScreen(screenName, edge) {
    var position = edge ?? Settings.getBarPositionForScreen(screenName);
    var barHeight = getBarHeightForScreen(screenName, position);
    var capsuleHeight = getCapsuleHeightForScreen(screenName, position);
    var isVertical = position === "left" || position === "right";
    return getBarFontSizeForDensity(barHeight, capsuleHeight, isVertical);
  }
}
