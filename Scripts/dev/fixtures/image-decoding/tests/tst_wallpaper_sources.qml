import QtQuick
import QtTest
import "../../../../../Helpers/WallpaperSources.js" as Sources
import "../../../../../builtin/plugins/builtin-wallpapers/PictureNames.js" as Pictures

TestCase {
  name: "WallpaperSources"

  function test_menuListsInstalledEnabledSources() {
    const entries = Sources.wallpaperSources({
                                               good: {
                                                 name: "Pictures",
                                                 icon: "photo",
                                                 entryPoints: {
                                                   wallpapers: "View.qml"
                                                 }
                                               },
                                               unnamed: {
                                                 name: "No icon",
                                                 entryPoints: {
                                                   wallpapers: "View.qml"
                                                 }
                                               },
                                               disabled: {
                                                 name: "Disabled",
                                                 entryPoints: {
                                                   wallpapers: "View.qml"
                                                 }
                                               },
                                               legacy: {
                                                 name: "Unsupported",
                                                 entryPoints: {
                                                   wallpapers: "."
                                                 }
                                               },
                                               plain: {
                                                 name: "Not a source"
                                               }
                                             }, {
                                               good: {
                                                 enabled: true
                                               },
                                               unnamed: {
                                                 enabled: true
                                               },
                                               legacy: {
                                                 enabled: true
                                               },
                                               plain: {
                                                 enabled: true
                                               }
                                             }, {
                                               legacy: true
                                             });
    compare(entries, [
              {
                key: "good",
                name: "Pictures",
                icon: "photo"
              },
              {
                key: "unnamed",
                name: "No icon",
                icon: "wallpaper-selector"
              }
            ]);
    compare(Sources.resolveActiveSource(entries, "good"), entries[0]);
    compare(Sources.resolveActiveSource(entries, "disabled"), null);
  }

  function test_selectionPreservesHeaderAuthority() {
    compare(Sources.selectionTarget("HDMI-2", false, "dark"), {
              screen: "HDMI-2",
              slot: "dark"
            });
    compare(Sources.selectionTarget("HDMI-2", true, "light"), {
              screen: undefined,
              slot: "light"
            });
    compare(Sources.selectionTarget("", false, "dark"), null);
    compare(Sources.selectionTarget("", true, "light"), {
              screen: undefined,
              slot: "light"
            });
  }

  function test_pictureNamesPreserveLiteralPaths() {
    const rows = [
            {
              fileName: "Dawn # 20%.PNG",
              filePath: "/pictures/Dawn # 20%.PNG"
            },
            {
              fileName: "Dusk.jpg",
              filePath: "/pictures/Dusk.jpg"
            }
          ];
    const model = {
      get: function (i, role) {
        return rows[i][role];
      }
    };
    const all = [
            {
              name: rows[0].fileName,
              path: rows[0].filePath
            },
            {
              name: rows[1].fileName,
              path: rows[1].filePath
            }
          ];
    compare(Pictures.filteredPictures(model, rows.length, " "), all);
    compare(Pictures.filteredPictures(model, rows.length, " dAWn # "), [all[0]]);
    compare(Pictures.filteredPictures(model, rows.length, "%"), [all[0]]);
    compare(Pictures.filteredPictures(model, rows.length, "none"), []);
  }

  function test_navigationIndex() {
    compare(Pictures.navigationIndex(Qt.Key_Home, 6, 9, 4), 0);
    compare(Pictures.navigationIndex(Qt.Key_End, 3, 9, 4), 8);
    compare(Pictures.navigationIndex(Qt.Key_PageUp, 6, 9, 4), 2);
    compare(Pictures.navigationIndex(Qt.Key_PageDown, 6, 9, 4), 8);
    compare(Pictures.navigationIndex(Qt.Key_PageUp, 1, 9, 4), 0);
    compare(Pictures.navigationIndex(Qt.Key_PageDown, 0, 0, 4), -1);
    compare(Pictures.navigationIndex(Qt.Key_Left, 4, 9, 4), -1);
  }
}
