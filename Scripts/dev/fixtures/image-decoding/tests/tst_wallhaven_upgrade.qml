import QtQuick
import QtTest
import "../../../../../Commons/Migrations/SettingsMigrationSource.js" as Migration
import "../../../../../Helpers/WallhavenUpgrade.js" as Upgrade

TestCase {
  name: "WallhavenUpgrade"

  function test_importAndOfferOnlyTrustTheCatalogEntry() {
    const catalog = "https://github.com/atmosphera-dev/atmosphera-plugins";
    verify(Upgrade.isWallhavenCatalogEntry("wallhaven", catalog));
    verify(!Upgrade.isWallhavenCatalogEntry("wallhaven", "file:///home/tester/example"));
    verify(!Upgrade.isWallhavenCatalogEntry("wallhaven", "https://github.com/third-party/plugins"));
    verify(!Upgrade.isWallhavenCatalogEntry("other", catalog));
  }

  function test_offersOnlyForCurrentFilesAndOnlyOnce() {
    verify(!Upgrade.wallhavenOfferNeeded({}, false, false));
    verify(!Upgrade.wallhavenOfferNeeded({
                                           left: "/wallhaven-renders/local.jpg"
                                         }, false, false));
    verify(!Upgrade.wallhavenOfferNeeded({
                                           left: "/images/not-wallhaven-abcdef.jpg"
                                         }, false, false));
    const screens = {
      left: "/images/local.jpg",
      right: "/images/wallhaven-abcdef.png"
    };
    verify(Upgrade.wallhavenOfferNeeded(screens, false, false));
    verify(!Upgrade.wallhavenOfferNeeded(screens, true, false));
    verify(!Upgrade.wallhavenOfferNeeded(screens, false, true));
  }

  function test_importMapsLegacyKeysWithoutOverwritingExplicitChoices() {
    const legacy = {
      wallhavenApiKey: "fixture",
      wallhavenCategories: "100",
      wallhavenOrder: "asc",
      wallhavenPurity: "100",
      wallhavenQuery: "forest",
      wallhavenRatios: "16x9",
      wallhavenResolutionHeight: "1080",
      wallhavenResolutionWidth: "1920",
      wallhavenResolutionMode: "exact",
      wallhavenSorting: "date_added",
      directory: "/pictures"
    };
    const saved = {
      categories: "111",
      apiKey: ""
    };
    compare(Upgrade.importLegacyWallhavenSettings(legacy, saved, key => key === "wallhavenQuery" ? "legacy" : "wallpaper"), {
              order: "asc",
              purity: "100",
              query: "forest",
              ratios: "16x9",
              resolutionHeight: "1080",
              resolutionWidth: "1920",
              resolutionMode: "exact",
              sorting: "date_added"
            });
    compare(saved, {
              categories: "111",
              apiKey: ""
            });
    compare(legacy.wallhavenApiKey, "fixture");
    compare(Upgrade.importLegacyWallhavenSettings({}, {}, () => "wallpaper"), {});
  }

  function test_importOnlyCopiesAuthoredSettings() {
    const legacy = {
      wallhavenSorting: "relevance",
      wallhavenApiKey: "",
      wallhavenOrder: "desc"
    };
    const sources = {
      wallhavenSorting: "",
      wallhavenApiKey: "legacy",
      wallhavenOrder: "wallpaper"
    };
    compare(Upgrade.importLegacyWallhavenSettings(legacy, {}, key => sources[key]), {
              apiKey: "",
              order: "desc"
            });
  }

  function test_legacySourcesDoNotClaimWallhavenDefaults() {
    const transform = eval("(" + Migration.transform + ")");
    const wall = {
      wallhavenApiKey: "",
      wallhavenSorting: "relevance",
      wallhavenOfferSeen: false,
      directory: "/pictures"
    };
    const authored = {
      wallhavenApiKey: "",
      directory: "/pictures"
    };
    for (const sourceId of ["legacy", "wallpaper"]) {
      const flat = sourceId === "legacy";
      const values = flat ? {
                              wallpaper: Object.assign({}, wall)
                            } : Object.assign({}, wall);
      const raw = flat ? {
                           settingsVersion: 67,
                           wallpaper: authored
                         } : authored;
      const outcome = transform({
                                  source: {
                                    presence: "present",
                                    sourceId
                                  },
                                  values,
                                  raw,
                                  compatibilityRaw: {}
                                });
      compare(flat ? outcome.values.wallpaper : outcome.values, {
                wallhavenApiKey: "",
                wallhavenOfferSeen: false,
                directory: "/pictures"
              });
      compare(authored.wallhavenApiKey, "");
    }
  }
}
