import QtQuick
import qs.Commons

QtObject {
  id: root

  readonly property PluginThemeSource.Values theme: projection.values
  readonly property bool supportsBarMetricsForEdge: true

  readonly property PluginThemeSource _projection: PluginThemeSource {
    id: projection
    styleValues: Style
    palette: AtmoColor
    barSizes: root
  }

  function getBarHeightForScreen(screenName, edge): real {
    return Style.getBarHeightForScreen(screenName, edge);
  }
  function getCapsuleHeightForScreen(screenName, edge): real {
    return Style.getCapsuleHeightForScreen(screenName, edge);
  }
  function getBarFontSizeForScreen(screenName, edge): real {
    return Style.getBarFontSizeForScreen(screenName, edge);
  }
}
