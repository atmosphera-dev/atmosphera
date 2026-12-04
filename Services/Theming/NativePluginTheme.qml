import QtQuick
import qs.Commons

QtObject {
  id: root

  readonly property PluginThemeSource.Values theme: projection.values

  readonly property PluginThemeSource _projection: PluginThemeSource {
    id: projection
    styleValues: Style
    palette: AtmoColor
    barSizes: root
  }

  function getBarHeightForScreen(screenName): real {
    return Style.getBarHeightForScreen(screenName);
  }
  function getCapsuleHeightForScreen(screenName): real {
    return Style.getCapsuleHeightForScreen(screenName);
  }
  function getBarFontSizeForScreen(screenName): real {
    return Style.getBarFontSizeForScreen(screenName);
  }
}
