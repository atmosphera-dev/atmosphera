pragma ComponentBehavior: Bound

import QtQuick
import "../../Helpers/StyleMath.js" as StyleMath
import "ThemeColorKeys.js" as ColorKeys

QtObject {
  id: root

  required property var styleValues
  required property var palette
  required property var barSizes
  property var barValues: styleValues

  // The host retains this adapter. Consumers get only the values object.
  readonly property Values values: root._publishedValues
  // Retain the JS wrapper as well as the statically owned QML object.
  readonly property var _publishedValues: root.installColorKeyModel(root._values)
  readonly property Values _values: Values {}

  function installColorKeyModel(value: Values): Values {
    // Qt's array mutators can bypass Object.freeze. Never share the array.
    Object.defineProperty(value, "colorKeyModel", {
                            get: function colorKeyModelSnapshot() {
                              return ColorKeys.freezeColorKeyModel(root.palette.colorKeyModel);
                            }
                          });
    return value;
  }

  component Values: QtObject {
    readonly property color mPrimary: root.palette.mPrimary
    readonly property color mOnPrimary: root.palette.mOnPrimary
    readonly property color mSecondary: root.palette.mSecondary
    readonly property color mOnSecondary: root.palette.mOnSecondary
    readonly property color mTertiary: root.palette.mTertiary
    readonly property color mOnTertiary: root.palette.mOnTertiary
    readonly property color mStandout: root.palette.mStandout
    readonly property color mOnStandout: root.palette.mOnStandout
    readonly property color mError: root.palette.mError
    readonly property color mOnError: root.palette.mOnError
    readonly property color mSurface: root.palette.mSurface
    readonly property color mOnSurface: root.palette.mOnSurface
    readonly property color mSurfaceVariant: root.palette.mSurfaceVariant
    readonly property color mOnSurfaceVariant: root.palette.mOnSurfaceVariant
    readonly property color mOutline: root.palette.mOutline
    readonly property color mShadow: root.palette.mShadow
    readonly property color mHover: root.palette.mHover
    readonly property color mOnHover: root.palette.mOnHover
    readonly property bool isTransitioning: root.palette.isTransitioning

    readonly property real fontSizeXXS: root.styleValues.fontSizeXXS
    readonly property real fontSizeXS: root.styleValues.fontSizeXS
    readonly property real fontSizeS: root.styleValues.fontSizeS
    readonly property real fontSizeM: root.styleValues.fontSizeM
    readonly property real fontSizeL: root.styleValues.fontSizeL
    readonly property real fontSizeXL: root.styleValues.fontSizeXL
    readonly property real fontSizeXXL: root.styleValues.fontSizeXXL
    readonly property real fontSizeXXXL: root.styleValues.fontSizeXXXL
    readonly property int fontWeightRegular: root.styleValues.fontWeightRegular
    readonly property int fontWeightMedium: root.styleValues.fontWeightMedium
    readonly property int fontWeightSemiBold: root.styleValues.fontWeightSemiBold
    readonly property int fontWeightBold: root.styleValues.fontWeightBold
    readonly property real opacityNone: root.styleValues.opacityNone
    readonly property real opacityMedium: root.styleValues.opacityMedium
    readonly property real opacityHeavy: root.styleValues.opacityHeavy
    readonly property real opacityFull: root.styleValues.opacityFull
    readonly property int shadowBlurMax: root.styleValues.shadowBlurMax
    readonly property int tooltipDelay: root.styleValues.tooltipDelay
    readonly property int tooltipDelayLong: root.styleValues.tooltipDelayLong
    readonly property int pillDelay: root.styleValues.pillDelay
    readonly property real baseWidgetSize: root.styleValues.baseWidgetSize
    readonly property real sliderWidth: root.styleValues.sliderWidth

    readonly property real uiScaleRatio: root.styleValues.uiScaleRatio
    readonly property int borderS: root.styleValues.borderS
    readonly property int borderM: root.styleValues.borderM
    readonly property int borderL: root.styleValues.borderL
    readonly property int marginXXXS: root.styleValues.marginXXXS
    readonly property int marginXXS: root.styleValues.marginXXS
    readonly property int marginXS: root.styleValues.marginXS
    readonly property int marginS: root.styleValues.marginS
    readonly property int marginM: root.styleValues.marginM
    readonly property int marginL: root.styleValues.marginL
    readonly property int marginXL: root.styleValues.marginXL
    readonly property int margin2XXS: root.styleValues.margin2XXS
    readonly property int margin2XS: root.styleValues.margin2XS
    readonly property int margin2S: root.styleValues.margin2S
    readonly property int margin2M: root.styleValues.margin2M
    readonly property int margin2L: root.styleValues.margin2L
    readonly property int margin2XL: root.styleValues.margin2XL
    readonly property int radiusXXXS: root.styleValues.radiusXXXS
    readonly property int radiusXXS: root.styleValues.radiusXXS
    readonly property int radiusXS: root.styleValues.radiusXS
    readonly property int radiusS: root.styleValues.radiusS
    readonly property int radiusM: root.styleValues.radiusM
    readonly property int radiusL: root.styleValues.radiusL
    readonly property int iRadiusXXXS: root.styleValues.iRadiusXXXS
    readonly property int iRadiusXXS: root.styleValues.iRadiusXXS
    readonly property int iRadiusXS: root.styleValues.iRadiusXS
    readonly property int iRadiusS: root.styleValues.iRadiusS
    readonly property int iRadiusM: root.styleValues.iRadiusM
    readonly property int iRadiusL: root.styleValues.iRadiusL

    readonly property int animationFast: root.styleValues.animationFast
    readonly property int animationNormal: root.styleValues.animationNormal
    readonly property int animationSlow: root.styleValues.animationSlow
    readonly property int animationSlowest: root.styleValues.animationSlowest
    readonly property color capsuleColor: root.styleValues.capsuleColor
    readonly property color capsuleBorderColor: root.styleValues.capsuleBorderColor
    readonly property int capsuleBorderWidth: root.styleValues.capsuleBorderWidth
    readonly property color boxBorderColor: root.styleValues.boxBorderColor

    function resolveColorKey(key): var {
      return ColorKeys.resolveColorKey(root.palette, key);
    }
    function resolveOnColorKey(key): var {
      return ColorKeys.resolveOnColorKey(root.palette, key);
    }
    function resolveColorKeyOptional(key): var {
      return ColorKeys.resolveColorKeyOptional(root.palette, key);
    }
    function pixelAlignCenter(containerSize, contentSize): real {
      return StyleMath.pixelAlignCenter(containerSize, contentSize);
    }
    function toOdd(n): real {
      return StyleMath.toOdd(n);
    }

    readonly property real barHeight: root.barValues.barHeight
    readonly property real capsuleHeight: root.barValues.capsuleHeight
    readonly property real barFontSize: root.barValues.barFontSize
    readonly property bool supportsBarMetricsForEdge: root.barSizes.supportsBarMetricsForEdge === true

    function getBarHeightForScreen(screenName, edge): real {
      return supportsBarMetricsForEdge ? root.barSizes.getBarHeightForScreen(screenName, edge) : root.barSizes.getBarHeightForScreen(screenName);
    }
    function getCapsuleHeightForScreen(screenName, edge): real {
      return supportsBarMetricsForEdge ? root.barSizes.getCapsuleHeightForScreen(screenName, edge) : root.barSizes.getCapsuleHeightForScreen(screenName);
    }
    function getBarFontSizeForScreen(screenName, edge): real {
      return supportsBarMetricsForEdge ? root.barSizes.getBarFontSizeForScreen(screenName, edge) : root.barSizes.getBarFontSizeForScreen(screenName);
    }
  }
}
