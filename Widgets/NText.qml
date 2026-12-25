import QtQuick
import QtQuick.Layouts
import "../Helpers/StyleMath.js" as StyleMath
import qs.Commons
import qs.Widgets

Text {
  id: root

  property bool richTextEnabled: false
  property bool markdownTextEnabled: false
  property string family: Settings.data.ui.fontDefault
  property real pointSize: Style.fontSizeM
  property bool applyUiScale: true
  // Callers may bind font.family directly. This is a copy, not a binding: the
  // point size below notifies the same font property and would loop.
  property string _renderedFamily: ""
  onFontChanged: _renderedFamily = root.font.family
  Component.onCompleted: _renderedFamily = root.font.family
  property real fontScale: {
    const fontScale = StyleMath.fontScaleForFamily(root._renderedFamily || root.family, Settings.data.ui.fontDefault, Settings.data.ui.fontDefaultScale, Settings.data.ui.fontFixedScale);
    if (applyUiScale) {
      return fontScale * Style.uiScaleRatio;
    }
    return fontScale;
  }
  property var features: ({})

  opacity: enabled ? 1.0 : 0.6
  font.family: root.family
  font.weight: Style.fontWeightMedium
  font.pointSize: Math.max(1, root.pointSize * fontScale)
  font.features: root.features
  color: AtmoColor.mOnSurface
  elide: Text.ElideRight
  wrapMode: Text.NoWrap
  verticalAlignment: Text.AlignVCenter

  textFormat: {
    if (root.richTextEnabled) {
      return Text.RichText;
    } else if (root.markdownTextEnabled) {
      return Text.MarkdownText;
    }
    return Text.PlainText;
  }
}
