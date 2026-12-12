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
  property var paletteDefaults: null
  property var styleDefaults: null

  // The host retains this adapter. Consumers get only the values object.
  readonly property Values values: root._publishedValues
  // Retain the JS wrapper as well as the statically owned QML object.
  readonly property var _publishedValues: root.installColorKeyModel(root._values)
  readonly property Values _values: Values {}

  function providerValue(provider, defaults, name: string): var {
    // During engine teardown a provider wrapper can survive its members.
    return provider?.[name] ?? defaults?.[name];
  }

  function installColorKeyModel(value: Values): Values {
    // Qt's array mutators can bypass Object.freeze. Never share the array.
    Object.defineProperty(value, "colorKeyModel", {
                            get: function colorKeyModelSnapshot() {
                              return ColorKeys.freezeColorKeyModel(root.providerValue(root.palette, root.paletteDefaults, "colorKeyModel"));
                            }
                          });
    return value;
  }

  component Values: QtObject {
    readonly property color mPrimary: root.providerValue(root.palette, root.paletteDefaults, "mPrimary")
    readonly property color mOnPrimary: root.providerValue(root.palette, root.paletteDefaults, "mOnPrimary")
    readonly property color mSecondary: root.providerValue(root.palette, root.paletteDefaults, "mSecondary")
    readonly property color mOnSecondary: root.providerValue(root.palette, root.paletteDefaults, "mOnSecondary")
    readonly property color mTertiary: root.providerValue(root.palette, root.paletteDefaults, "mTertiary")
    readonly property color mOnTertiary: root.providerValue(root.palette, root.paletteDefaults, "mOnTertiary")
    readonly property color mStandout: root.providerValue(root.palette, root.paletteDefaults, "mStandout")
    readonly property color mOnStandout: root.providerValue(root.palette, root.paletteDefaults, "mOnStandout")
    readonly property color mError: root.providerValue(root.palette, root.paletteDefaults, "mError")
    readonly property color mOnError: root.providerValue(root.palette, root.paletteDefaults, "mOnError")
    readonly property color mSurface: root.providerValue(root.palette, root.paletteDefaults, "mSurface")
    readonly property color mOnSurface: root.providerValue(root.palette, root.paletteDefaults, "mOnSurface")
    readonly property color mSurfaceVariant: root.providerValue(root.palette, root.paletteDefaults, "mSurfaceVariant")
    readonly property color mOnSurfaceVariant: root.providerValue(root.palette, root.paletteDefaults, "mOnSurfaceVariant")
    readonly property color mOutline: root.providerValue(root.palette, root.paletteDefaults, "mOutline")
    readonly property color mShadow: root.providerValue(root.palette, root.paletteDefaults, "mShadow")
    readonly property color mHover: root.providerValue(root.palette, root.paletteDefaults, "mHover")
    readonly property color mOnHover: root.providerValue(root.palette, root.paletteDefaults, "mOnHover")
    readonly property bool isTransitioning: root.providerValue(root.palette, root.paletteDefaults, "isTransitioning")

    readonly property real fontSizeXXS: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeXXS")
    readonly property real fontSizeXS: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeXS")
    readonly property real fontSizeS: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeS")
    readonly property real fontSizeM: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeM")
    readonly property real fontSizeL: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeL")
    readonly property real fontSizeXL: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeXL")
    readonly property real fontSizeXXL: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeXXL")
    readonly property real fontSizeXXXL: root.providerValue(root.styleValues, root.styleDefaults, "fontSizeXXXL")
    readonly property int fontWeightRegular: root.providerValue(root.styleValues, root.styleDefaults, "fontWeightRegular")
    readonly property int fontWeightMedium: root.providerValue(root.styleValues, root.styleDefaults, "fontWeightMedium")
    readonly property int fontWeightSemiBold: root.providerValue(root.styleValues, root.styleDefaults, "fontWeightSemiBold")
    readonly property int fontWeightBold: root.providerValue(root.styleValues, root.styleDefaults, "fontWeightBold")
    readonly property real opacityNone: root.providerValue(root.styleValues, root.styleDefaults, "opacityNone")
    readonly property real opacityMedium: root.providerValue(root.styleValues, root.styleDefaults, "opacityMedium")
    readonly property real opacityHeavy: root.providerValue(root.styleValues, root.styleDefaults, "opacityHeavy")
    readonly property real opacityFull: root.providerValue(root.styleValues, root.styleDefaults, "opacityFull")
    readonly property int shadowBlurMax: root.providerValue(root.styleValues, root.styleDefaults, "shadowBlurMax")
    readonly property int tooltipDelay: root.providerValue(root.styleValues, root.styleDefaults, "tooltipDelay")
    readonly property int tooltipDelayLong: root.providerValue(root.styleValues, root.styleDefaults, "tooltipDelayLong")
    readonly property int pillDelay: root.providerValue(root.styleValues, root.styleDefaults, "pillDelay")
    readonly property real baseWidgetSize: root.providerValue(root.styleValues, root.styleDefaults, "baseWidgetSize")
    readonly property real sliderWidth: root.providerValue(root.styleValues, root.styleDefaults, "sliderWidth")

    readonly property real uiScaleRatio: root.providerValue(root.styleValues, root.styleDefaults, "uiScaleRatio")
    readonly property int borderS: root.providerValue(root.styleValues, root.styleDefaults, "borderS")
    readonly property int borderM: root.providerValue(root.styleValues, root.styleDefaults, "borderM")
    readonly property int borderL: root.providerValue(root.styleValues, root.styleDefaults, "borderL")
    readonly property int marginXXXS: root.providerValue(root.styleValues, root.styleDefaults, "marginXXXS")
    readonly property int marginXXS: root.providerValue(root.styleValues, root.styleDefaults, "marginXXS")
    readonly property int marginXS: root.providerValue(root.styleValues, root.styleDefaults, "marginXS")
    readonly property int marginS: root.providerValue(root.styleValues, root.styleDefaults, "marginS")
    readonly property int marginM: root.providerValue(root.styleValues, root.styleDefaults, "marginM")
    readonly property int marginL: root.providerValue(root.styleValues, root.styleDefaults, "marginL")
    readonly property int marginXL: root.providerValue(root.styleValues, root.styleDefaults, "marginXL")
    readonly property int margin2XXS: root.providerValue(root.styleValues, root.styleDefaults, "margin2XXS")
    readonly property int margin2XS: root.providerValue(root.styleValues, root.styleDefaults, "margin2XS")
    readonly property int margin2S: root.providerValue(root.styleValues, root.styleDefaults, "margin2S")
    readonly property int margin2M: root.providerValue(root.styleValues, root.styleDefaults, "margin2M")
    readonly property int margin2L: root.providerValue(root.styleValues, root.styleDefaults, "margin2L")
    readonly property int margin2XL: root.providerValue(root.styleValues, root.styleDefaults, "margin2XL")
    readonly property int radiusXXXS: root.providerValue(root.styleValues, root.styleDefaults, "radiusXXXS")
    readonly property int radiusXXS: root.providerValue(root.styleValues, root.styleDefaults, "radiusXXS")
    readonly property int radiusXS: root.providerValue(root.styleValues, root.styleDefaults, "radiusXS")
    readonly property int radiusS: root.providerValue(root.styleValues, root.styleDefaults, "radiusS")
    readonly property int radiusM: root.providerValue(root.styleValues, root.styleDefaults, "radiusM")
    readonly property int radiusL: root.providerValue(root.styleValues, root.styleDefaults, "radiusL")
    readonly property int iRadiusXXXS: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusXXXS")
    readonly property int iRadiusXXS: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusXXS")
    readonly property int iRadiusXS: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusXS")
    readonly property int iRadiusS: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusS")
    readonly property int iRadiusM: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusM")
    readonly property int iRadiusL: root.providerValue(root.styleValues, root.styleDefaults, "iRadiusL")

    readonly property int animationFast: root.providerValue(root.styleValues, root.styleDefaults, "animationFast")
    readonly property int animationNormal: root.providerValue(root.styleValues, root.styleDefaults, "animationNormal")
    readonly property int animationSlow: root.providerValue(root.styleValues, root.styleDefaults, "animationSlow")
    readonly property int animationSlowest: root.providerValue(root.styleValues, root.styleDefaults, "animationSlowest")
    readonly property color capsuleColor: root.providerValue(root.styleValues, root.styleDefaults, "capsuleColor")
    readonly property color capsuleBorderColor: root.providerValue(root.styleValues, root.styleDefaults, "capsuleBorderColor")
    readonly property int capsuleBorderWidth: root.providerValue(root.styleValues, root.styleDefaults, "capsuleBorderWidth")
    readonly property color boxBorderColor: root.providerValue(root.styleValues, root.styleDefaults, "boxBorderColor")

    function resolveColorKey(key): var {
      return ColorKeys.resolveColorKey(root._values, key);
    }
    function resolveOnColorKey(key): var {
      return ColorKeys.resolveOnColorKey(root._values, key);
    }
    function resolveColorKeyOptional(key): var {
      return ColorKeys.resolveColorKeyOptional(root._values, key);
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
