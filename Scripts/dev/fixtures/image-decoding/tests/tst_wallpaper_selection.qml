import QtTest
import "../../../../../Helpers/WallpaperSelection.js" as WallpaperSelection

TestCase {
  name: "WallpaperSelection"

  function test_resolveChangeSlot() {
    compare(WallpaperSelection.resolveChangeSlot("light", true), "light");
    compare(WallpaperSelection.resolveChangeSlot("dark", false), "dark");
    compare(WallpaperSelection.resolveChangeSlot(undefined, true), "dark");
    compare(WallpaperSelection.resolveChangeSlot(undefined, false), "light");
    compare(WallpaperSelection.resolveChangeSlot("bogus", true), "dark");
    compare(WallpaperSelection.resolveChangeSlot("DARK", false), "light");
  }

  function test_directoryChangeScreens_data() {
    return [
          {
            tag: "shared-or-mode-edit",
            defaultOnly: false,
            names: ["default", "custom", "empty"]
          },
          {
            tag: "default-edit-in-per-monitor-mode",
            defaultOnly: true,
            names: ["default", "empty"]
          }
        ];
  }

  function test_directoryChangeScreens(row) {
    const config = {
      custom: {
        directory: "/custom"
      },
      empty: {
        directory: ""
      }
    };
    const screens = [
            {
              name: "default"
            },
            {
              name: "custom"
            },
            {
              name: "empty"
            }
          ];
    compare(WallpaperSelection.directoryChangeScreens(screens, row.defaultOnly, name => config[name]), row.names);
  }

  function test_changedDirectories() {
    const screens = [
            {
              name: "A"
            },
            {
              name: "B"
            }
          ];
    const before = WallpaperSelection.screenDirectories(screens, name => "/" + name);
    compare(before, {
              A: "/A",
              B: "/B"
            });
    compare(WallpaperSelection.changedDirectories(before, WallpaperSelection.screenDirectories(screens, name => "/" + name)), []);
    compare(WallpaperSelection.changedDirectories(before, {
                                                    A: "/A",
                                                    B: ""
                                                  }), ["B"]);
    compare(WallpaperSelection.changedDirectories(before, {
                                                    B: "/B",
                                                    C: "/C"
                                                  }), ["C"]);
  }

  function test_samePath() {
    const normalize = path => path.replace("~", "/home/me");
    verify(WallpaperSelection.samePath("~/a.png", "/home/me/a.png", normalize));
    verify(!WallpaperSelection.samePath("/a.png", "/b.png", normalize));
    verify(!WallpaperSelection.samePath("", "", normalize));
    verify(!WallpaperSelection.samePath(undefined, "/a.png", normalize));
  }

  function test_forgetBrowsePaths() {
    const previous = {
      default: "/main/inner/nested",
      custom: "/custom/nested"
    };
    compare(WallpaperSelection.forgetBrowsePaths(previous, ["default", "missing"]), {
              custom: "/custom/nested"
            });
    compare(WallpaperSelection.forgetBrowsePaths(previous, ["default", "custom"]), {});
    compare(previous.default, "/main/inner/nested");
  }

  function test_configuredWallpaperPaths_emptyDirectory() {
    function entries() {
      fail("An empty directory must not query the shared rows");
      return [
            {
              path: "/pool/image.png"
            }
          ];
    }
    compare(WallpaperSelection.configuredWallpaperPaths("", "output", entries), []);
  }

  function test_configuredWallpaperPaths_keepsSharedOrder() {
    function entries(name) {
      compare(name, "output");
      return [
            {
              path: "/pool/favorite.png"
            },
            {
              path: "/main/image.png"
            }
          ];
    }
    compare(WallpaperSelection.configuredWallpaperPaths("/main", "output", entries), ["/pool/favorite.png", "/main/image.png"]);
  }

  function test_configuredWallpaperPaths_noRows() {
    function entries() {
      return [];
    }
    compare(WallpaperSelection.configuredWallpaperPaths("/main", "output", entries), []);
  }

  function test_initialSelection_data() {
    return [
          {
            tag: "no-rows",
            selection: "",
            paths: [],
            current: "/current.jpg",
            expected: "",
            lookups: []
          },
          {
            tag: "keep-explicit",
            selection: "/selected.jpg",
            paths: ["/first.jpg"],
            current: "/first.jpg",
            expected: "/selected.jpg",
            lookups: []
          },
          {
            tag: "first-row",
            selection: "",
            paths: ["/first.jpg", "/second.jpg"],
            current: "/missing.jpg",
            expected: "/first.jpg",
            lookups: ["output-b"]
          },
          {
            tag: "current-row",
            selection: "",
            paths: ["/first.jpg", "/second.jpg"],
            current: "/second.jpg",
            expected: "/second.jpg",
            lookups: ["output-b"]
          }
        ];
  }

  function test_initialSelection(row) {
    const lookups = [];
    function currentPath(name) {
      lookups.push(name);
      return row.current;
    }
    compare(WallpaperSelection.initialSelection(row.selection, row.paths, "output-b", currentPath), row.expected);
    compare(lookups, row.lookups);
  }

  function test_acceptedSuggestion_data() {
    // suggested, shown, validated, current, accepted
    return [["/a", "/a", "/a", "/b", "/a"], ["/a", "/c", "/a", "/b", ""], ["/a", "/a", "/c", "/b", ""], ["/a", "/a", "/a", "/a", ""], ["", "", "", "/b", ""]].map(row => ({
      tag: row.join(),
      row: row
    }));
  }

    function test_acceptedSuggestion(data) {
    const [suggested, shown, validated, current, accepted] = data.row;
    compare(WallpaperSelection.acceptedSuggestion(suggested, shown, validated, current), accepted);
  }

    function test_submittedWallpaper() {
    compare(WallpaperSelection.submittedWallpaper("/picked", "/offered", false), "/picked");
    compare(WallpaperSelection.submittedWallpaper("/picked", "/offered", true), "/picked");
    compare(WallpaperSelection.submittedWallpaper("", "/offered", false), "/offered");
    compare(WallpaperSelection.submittedWallpaper("", "/offered", true), "");
  }

    function test_apply_data() {
    return [
    {
    tag: "local-ready",
    path: "/main/local.jpg",
    status: "ready",
    themes: ["/main/local.jpg"]
  },
    {
    tag: "local-failed",
    path: "/main/local.jpg",
    status: "failed",
    themes: []
  },
    {
    tag: "remote-ready",
    path: "https://example.invalid/a.jpg",
    retention: "/saved",
    kept: "/saved/a.jpg",
    status: "ready",
    themes: ["/saved/a.jpg"]
  },
    {
    tag: "remote-failed",
    path: "https://example.invalid/a.jpg",
    retention: "/saved",
    status: "failed",
    themes: []
  },
    {
    tag: "theme-disabled",
    path: "/main/local.jpg",
    status: "ready",
    restore: false,
    themes: []
  }
    ];
  }

    function test_apply(row) {
    const calls = [];
    const ticket = {
    id: 17
  };
    const names = row.status === "ready" ? ["Virtual-1", "Virtual-2"] : [];
    const detail = {
    status: row.status,
    originalPath: row.kept
  };
    let complete;
    function onSettled() {
    fail("Caller owns the settlement observer; apply must forward it unchanged");
  }
    function onComplete(success, screens, result) {
    calls.push(["complete", success, screens, result]);
  }
    const service = {
    changeWallpaper(path, screen, slot, callback, retention, settled) {
    compare([path, screen, slot, retention], [row.path, "Virtual-1", "dark", row.retention]);
    verify(settled === onSettled);
    complete = callback;
    return ticket;
  },
    applyFavoriteTheme(path, screen, slot) {
    calls.push(["theme", path, screen, slot]);
  }
  };
    const target = {
    screenName: "Virtual-1",
    appearance: "invalid",
    restoreFavoriteTheme: row.restore,
    onSettled,
    onComplete
  };
    const entry = {
    path: row.path,
    retentionDirectory: row.retention
  };
    verify(WallpaperSelection.apply(entry, target, true, service) === ticket);
    compare(calls, []);
    const success = row.status === "ready";
    complete(success, names, detail);
    const expected = [];
    for (const path of row.themes) {
    for (const name of names)
    expected.push(["theme", path, name, "dark"]);
  }
    expected.push(["complete", success, names, detail]);
    compare(calls, expected);
  }

    function test_applyRejectsInvalidEntriesWithoutStartingTicket() {
    const service = {};
    compare(WallpaperSelection.apply(null, {}, false, service), null);
    compare(WallpaperSelection.apply({
    path: "/main",
    isDirectory: true
  }, {}, false, service), null);
    compare(WallpaperSelection.apply({
    path: ""
  }, {}, false, service), null);
  }
  }
