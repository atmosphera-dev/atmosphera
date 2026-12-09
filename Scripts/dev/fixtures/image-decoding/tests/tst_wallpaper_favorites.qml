import QtQuick
import QtTest
import "../../../../../Helpers/WallpaperFavorites.js" as Favorites
import "../../../../../Services/Files/FilePaths.js" as Paths
import "../../../../../Services/Plugins" as Plugins

TestCase {
  name: "WallpaperFavorites"

  Plugins.PluginWallpaperApi {
    id: facade
  }

  function cleanup() {
    facade.favoriteRoute = null;
    facade.setFavoriteRoute = null;
  }

  function test_detachedPresentationAndExplicitWrite() {
    const path = "/wallpapers/one #%.png";
    const entry = {
      appearance: "dark",
      paletteColors: ["#112233"],
      colorScheme: "Private shell detail"
    };
    const calls = [];
    function lookup(value) {
      return value === path ? entry : null;
    }
    function write(value, on) {
      calls.push([value, on]);
      return true;
    }
    facade.favoriteRoute = lookup;
    facade.setFavoriteRoute = write;
    const favorite = facade.favorite(path);
    compare(favorite, {
              appearance: "dark",
              paletteColors: ["#112233"]
            });
    favorite.paletteColors.push("#445566");
    compare(facade.favorite(path).paletteColors, ["#112233"]);
    verify(facade.isFavorite(path));
    verify(!facade.isFavorite("/other.png"));
    verify(facade.setFavorite(path, true));
    verify(facade.setFavorite(path, false));
    verify(!facade.setFavorite("https://example.invalid/photo.png", true));
    verify(!facade.setFavorite(path, "false"));
    compare(calls, [[path, true], [path, false]]);
  }

  function test_missingCapability() {
    compare(facade.favorite("/a.png"), null);
    verify(!facade.isFavorite("/a.png"));
    verify(!facade.setFavorite("/a.png", true));
  }

  function test_intentsPreserveLinkedBehavior() {
    compare(Favorites.favoriteIntent(null, "light", false), true);
    compare(Favorites.favoriteIntent("dark", "light", false), false);
    compare(Favorites.favoriteIntent("dark", "light", true), true);
    compare(Favorites.favoriteIntent("dark", "dark", true), false);
  }

  function test_favoritePathPriority() {
    const ranks = new Set(["/first", "/second"]);
    compare(Paths.comparePriorityPaths(ranks, "/first", "/dir"), -1);
    compare(Paths.comparePriorityPaths(ranks, "/dir", "/first"), 1);
    compare(Paths.comparePriorityPaths(ranks, "/first", "/second"), 0);
    compare(Paths.comparePriorityPaths(ranks, "/dir", "/other"), 0);
  }
}
