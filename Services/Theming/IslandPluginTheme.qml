import QtQuick

QtObject {
  id: root

  property var palette: null
  property var styleValues: null
  property var layout: null
  property var placement: null
  property string entryPoint
  property real width
  property real height

  readonly property PluginThemeSource.Values values: projection.values
  readonly property string _edge: layout?.barPosition ?? placement?.edge ?? "none"
  readonly property real barHeight: layout?.barHeight ?? (entryPoint === "barWidget" ? (_edge === "left" || _edge === "right" ? width : height) : 0)
  readonly property real capsuleHeight: layout?.capsuleHeight ?? barHeight
  readonly property real barFontSize: layout?.barFontSize ?? 12

  function getBarHeightForScreen(_screenName): real {
    return barHeight;
  }
  function getCapsuleHeightForScreen(_screenName): real {
    return capsuleHeight;
  }
  function getBarFontSizeForScreen(_screenName): real {
    return barFontSize;
  }

  readonly property PluginThemeSource _projection: PluginThemeSource {
    id: projection
    styleValues: root.styleValues
    styleDefaults: root._defaultStyle
    palette: root.palette
    paletteDefaults: root._defaultPalette
    barValues: root
    barSizes: root
  }

  // Neutral starting values for previews without editor-supplied providers.
  // Nothing here binds to the desktop's palette, preferences or outputs.
  readonly property var _defaultPalette: ({
                                            mPrimary: Qt.color("#a8c7fa"),
                                            mOnPrimary: Qt.color("#062e6f"),
                                            mSecondary: Qt.color("#c2c7cf"),
                                            mOnSecondary: Qt.color("#282d34"),
                                            mTertiary: Qt.color("#dec6e0"),
                                            mOnTertiary: Qt.color("#402843"),
                                            mStandout: Qt.color("#ffd599"),
                                            mOnStandout: Qt.color("#422d0e"),
                                            mError: Qt.color("#ffb4ab"),
                                            mOnError: Qt.color("#690005"),
                                            mSurface: Qt.color("#202124"),
                                            mOnSurface: Qt.color("#e3e3e3"),
                                            mSurfaceVariant: Qt.color("#303134"),
                                            mOnSurfaceVariant: Qt.color("#c4c7c5"),
                                            mOutline: Qt.color("#8e918f"),
                                            mShadow: Qt.color("black"),
                                            mHover: Qt.color("#3c4043"),
                                            mOnHover: Qt.color("white"),
                                            isTransitioning: false,
                                            colorKeyModel: [
                                              {
                                                key: "primary",
                                                name: qsTr("Primary")
                                              },
                                              {
                                                key: "secondary",
                                                name: qsTr("Secondary")
                                              },
                                              {
                                                key: "tertiary",
                                                name: qsTr("Tertiary")
                                              },
                                              {
                                                key: "standout",
                                                name: qsTr("Standout")
                                              },
                                              {
                                                key: "error",
                                                name: qsTr("Error")
                                              }
                                            ]
                                          })

  readonly property var _defaultStyle: ({
                                          fontSizeXXS: 8,
                                          fontSizeXS: 9,
                                          fontSizeS: 10,
                                          fontSizeM: 11,
                                          fontSizeL: 13,
                                          fontSizeXL: 16,
                                          fontSizeXXL: 18,
                                          fontSizeXXXL: 24,
                                          fontWeightRegular: 400,
                                          fontWeightMedium: 500,
                                          fontWeightSemiBold: 600,
                                          fontWeightBold: 700,
                                          opacityNone: 0,
                                          opacityMedium: 0.5,
                                          opacityHeavy: 0.75,
                                          opacityFull: 1,
                                          shadowBlurMax: 22,
                                          tooltipDelay: 300,
                                          tooltipDelayLong: 1200,
                                          pillDelay: 500,
                                          baseWidgetSize: 33,
                                          sliderWidth: 200,
                                          uiScaleRatio: 1,
                                          borderS: 1,
                                          borderM: 2,
                                          borderL: 3,
                                          marginXXXS: 1,
                                          marginXXS: 2,
                                          marginXS: 4,
                                          marginS: 6,
                                          marginM: 9,
                                          marginL: 13,
                                          marginXL: 18,
                                          margin2XXS: 4,
                                          margin2XS: 8,
                                          margin2S: 12,
                                          margin2M: 18,
                                          margin2L: 26,
                                          margin2XL: 36,
                                          radiusXXXS: 3,
                                          radiusXXS: 4,
                                          radiusXS: 8,
                                          radiusS: 12,
                                          radiusM: 16,
                                          radiusL: 20,
                                          iRadiusXXXS: 2,
                                          iRadiusXXS: 3,
                                          iRadiusXS: 6,
                                          iRadiusS: 9,
                                          iRadiusM: 12,
                                          iRadiusL: 15,
                                          animationFast: 0,
                                          animationNormal: 0,
                                          animationSlow: 0,
                                          animationSlowest: 0,
                                          capsuleColor: Qt.color("transparent"),
                                          capsuleBorderColor: Qt.color("transparent"),
                                          capsuleBorderWidth: 0,
                                          boxBorderColor: Qt.color("transparent")
                                        })
}
