import QtQuick
import QtTest
import "../../../../../Commons/Migrations/SettingsMigrationSource.js" as Migration
import "../../../../../Helpers/PluginProfileMigration.js" as Profile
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

  function test_activeSourceOnlyFallsBackToShippedLocalDisk() {
    const builtin = {
      key: "abc123:builtin-wallpapers"
    };
    const local = {
      key: "abc123:local-disk"
    };
    const lookalike = {
      key: "other:local-disk"
    };
    const entries = [builtin, lookalike, local];
    compare(Sources.resolveActiveSource(entries, builtin.key, local.key), builtin);
    compare(Sources.resolveActiveSource(entries, lookalike.key, local.key), lookalike);
    compare(Sources.resolveActiveSource(entries, "", local.key), local);
    compare(Sources.resolveActiveSource(entries, "gone", local.key), local);
    compare(Sources.resolveActiveSource([builtin, lookalike], "gone", local.key), null);
  }

  function test_panelTargetOnlyAcceptsMatchingFields() {
    const single = Sources.selectionTarget("HDMI-2", false, "dark");
    const all = Sources.selectionTarget("HDMI-2", true, "dark");
    verify(Sources.acceptsPanelTarget(single, undefined));
    verify(Sources.acceptsPanelTarget(single, {
                                        screen: "HDMI-2",
                                        slot: "dark",
                                        scope: "output"
                                      }));
    verify(Sources.acceptsPanelTarget(all, {
                                        slot: "dark"
                                      }));
    verify(!Sources.acceptsPanelTarget(single, {
                                         screen: "HDMI-1"
                                       }));
    verify(!Sources.acceptsPanelTarget(single, {
                                         slot: "light"
                                       }));
    verify(!Sources.acceptsPanelTarget(single, {
                                         scope: "workspace"
                                       }));
    verify(!Sources.acceptsPanelTarget(all, {
                                         screen: "HDMI-2"
                                       }));
    verify(!Sources.acceptsPanelTarget(all, {
                                         scope: "output"
                                       }));
  }

  function test_migrateWallpaperSourcePreservesLegacyPreferences() {
    const run = eval("(" + Migration.transform + ")");
    const localKey = "abc123:local-disk";
    for (const legacy of [
           {},
           {
             useWallhaven: true,
             wallhavenQuery: "sea"
           },
           {
             monitorPools: [
               {
                 name: "A",
                 pools: [
                   {
                     id: "pack",
                     active: true
                   }
                 ]
               }
             ]
           }
         ]) {
      const raw = {
        settingsVersion: 65,
        wallpaper: legacy
      };
      const result = run({
                           source: {
                             presence: "present",
                             sourceId: "legacy"
                           },
                           metadata: {
                             localDiskSource: localKey
                           },
                           raw: raw,
                           values: {
                             wallpaper: Object.assign({}, legacy)
                           },
                           compatibilityRaw: {
                             settingsVersion: 65,
                             wallpaper: Object.assign({}, legacy)
                           }
                         });
      const retained = Object.assign({}, legacy);
      delete retained.useWallhaven;
      delete retained.monitorPools;
      compare(result.values, {
                settingsVersion: 67,
                wallpaper: Object.assign({
                                           source: localKey
                                         }, retained)
              });
      compare(result.compatibilityRaw, {
                settingsVersion: 65,
                wallpaper: retained
              });
      compare(raw.wallpaper, legacy);
      verify(!Object.prototype.hasOwnProperty.call(raw.wallpaper, "source"));
      compare(result.effects, []);
    }
    const current = {
      settingsVersion: 66,
      wallpaper: {
        source: "abc123:builtin-wallpapers"
      }
    };
    compare(run({
                  source: {
                    presence: "present",
                    sourceId: "legacy"
                  },
                  metadata: {
                    localDiskSource: localKey
                  },
                  raw: current,
                  values: {
                    wallpaper: current.wallpaper
                  },
                  compatibilityRaw: current
                }).values, {
              settingsVersion: 67,
              wallpaper: current.wallpaper
            });
  }

  function test_splitWallpaperProjectionRetainsUnrelatedPreferences() {
    const run = eval("(" + Migration.transform + ")");
    const raw = {
      useWallhaven: true,
      monitorPools: [
        {
          name: "A"
        }
      ],
      wallhavenApiKey: "fixture",
      source: "user-choice",
      extra: 17
    };
    const before = JSON.stringify(raw);
    const result = run({
                         source: {
                           presence: "present",
                           sourceId: "wallpaper"
                         },
                         raw: raw,
                         values: Object.assign({}, raw),
                         compatibilityRaw: Object.assign({}, raw)
                       });
    const expected = {
      wallhavenApiKey: "fixture",
      source: "user-choice",
      extra: 17
    };
    compare(result.values, expected);
    compare(result.compatibilityRaw, expected);
    compare(JSON.stringify(raw), before);
  }

  function test_retireOnlyWrongPluginSourceUrl() {
    const old = {
      url: "https://github.com/atmosphera/atmosphera-wallpapers",
      name: "Renamed",
      enabled: true
    };
    const local = {
      url: "file:///home/tester/atmosphera-wallpapers",
      name: "Atmosphera Wallpapers",
      enabled: false
    };
    const correct = {
      url: "https://github.com/atmosphera-dev/atmosphera-wallpapers",
      name: "Atmosphera Wallpapers",
      enabled: false
    };
    const input = [local, old, correct, old];
    compare(Profile.retainedSources(input), [local, correct]);
    compare(Profile.retainedSources([local, correct]), [local, correct]);
    compare(input.length, 4);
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
