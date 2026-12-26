import QtTest
import "../../../../../Helpers/WallpaperOutput.js" as Output
import "../../../../../Helpers/WallpaperSelection.js" as Selection
import "../../../../../Helpers/WallpaperWorkspace.js" as Workspace

TestCase {
  name: "WallpaperWorkspace"

  function test_firstUnlinkedWorkspaceOverride() {
    const screens = [
            {
              name: "A"
            },
            {
              name: "B"
            }
          ];
    const split = {
      light: "/light",
      dark: "/dark"
    };
    const select = (entry, outputs, dark) => Selection.workspacePath(entry, outputs, screens, "A", dark, "/default");
    for (const example of [
           {
             outputs: {
               A: split
             },
             light: "/light",
             dark: "/dark"
           },
           {
             outputs: {
               B: split
             },
             light: "/light",
             dark: "/dark"
           },
           {
             outputs: {
               A: {
                 dark: "/only-dark"
               }
             },
             light: "/only-dark",
             dark: "/only-dark"
           },
           {
             outputs: {
               A: "/legacy"
             },
             light: "/legacy",
             dark: "/legacy"
           },
           {
             outputs: {},
             light: "/default",
             dark: "/default"
           }
         ]) {
      const seed = Selection.workspaceEntryForWrite(undefined, false, example.outputs, screens, "A", "/default");
      const darkOnly = Output.updatedEntry(seed, "/new-dark", "dark", false);
      compare(select(darkOnly, example.outputs, false), example.light);
      compare(select(darkOnly, example.outputs, true), "/new-dark");
      const lightOnly = Output.updatedEntry(seed, "/new-light", "light", false);
      compare(select(lightOnly, example.outputs, false), "/new-light");
      compare(select(lightOnly, example.outputs, true), example.dark);
    }

    const existing = {
      light: "/workspace-light",
      dark: "/workspace-dark"
    };
    const existingSeed = Selection.workspaceEntryForWrite(existing, false, {
                                                            A: split
                                                          }, screens, "A", "/default");
    compare(existingSeed, existing);
    compare(Output.updatedEntry(existingSeed, "/new-dark", "dark", false), {
              light: "/workspace-light",
              dark: "/new-dark"
            });
    const linkedSeed = Selection.workspaceEntryForWrite(undefined, true, {
                                                          A: split
                                                        }, screens, "A", "/default");
    compare(linkedSeed, undefined);
    compare(Output.updatedEntry(linkedSeed, "/link-both", "dark", true), {
              light: "/link-both",
              dark: "/link-both"
            });
  }

  function test_retireChanges() {
    const pending = {
      first: "first",
      second: "second"
    };
    const order = [];
    let route = "old";
    Workspace.retireChanges(pending, ticket => {
      order.push("release:" + ticket);
      delete pending[ticket];
      return true;
    }, () => {
      compare(Object.keys(pending), []);
      order.push("publish");
      route = "new";
    }, ticket => {
      order.push("settle:" + ticket);
      compare(route, "new");
      pending.replacement = route;
    });
    compare(order, ["release:first", "release:second", "publish", "settle:first", "settle:second"]);
    compare(pending, {
              replacement: "new"
            });
  }

  function test_key() {
    compare(Workspace.key(null, "A", true), "");
    compare(Workspace.key({
                            name: "work",
                            idx: 2
                          }, "A", true), '["name","work"]');
    compare(Workspace.key({
                            name: "work",
                            idx: 9
                          }, "B", true), '["name","work"]');
    compare(Workspace.key({
                            idx: 2,
                            id: 99
                          }, "A", true), '["screen","A",2]');
    compare(Workspace.key({
                            name: "work",
                            id: 0
                          }, "B", false), '["screen","B",0]');
    compare(Workspace.key({}, "A", false), "");
  }

  function test_nativeRoutingId() {
    compare(Workspace.key({
                            id: 102,
                            idx: 2,
                            routeId: 2
                          }, "A", false), '["screen","A",2]');
    compare(Workspace.key({
                            id: 202,
                            idx: 2,
                            routeId: 2
                          }, "A", false), '["screen","A",2]');
    compare(Workspace.key({
                            id: "2",
                            idx: 2,
                            routeId: "native-uuid"
                          }, "A", false), '["screen","A","native-uuid"]');
    compare(Workspace.key({
                            id: "2",
                            idx: 2,
                            routeId: ""
                          }, "A", false), "");
  }

  function test_routes() {
    const screens = [
            {
              name: "A"
            },
            {
              name: "B"
            }
          ];
    const rows = [
            {
              output: "A",
              idx: 4,
              id: 4,
              isActive: true
            },
            {
              output: "A",
              idx: 2,
              id: 2,
              isFocused: true
            },
            {
              idx: 1,
              id: 1,
              isFocused: true
            }
          ];
    compare(Workspace.routes(rows, screens, true, false, false), {
              active: {
                A: '["screen","A",4]'
              },
              first: {
                A: '["screen","A",2]',
                B: '["screen","B",1]'
              }
            });
    compare(Workspace.routes(rows, screens, false, true, true), {
              active: {
                A: '["screen","A",2]',
                B: '["screen","B",2]'
              },
              first: {
                A: '["screen","A",1]',
                B: '["screen","B",1]'
              }
            });
  }

  function test_columnOffset() {
    const active = {
      output: "A",
      isActive: true,
      id: 2,
      activeWindowId: 3
    };
    const windows = [
            {
              workspaceId: 2,
              id: 3,
              layout: {
                posInScrollingLayout: [1]
              }
            },
            {
              workspaceId: 2,
              id: 4,
              layout: {
                posInScrollingLayout: [3]
              }
            },
            {
              workspaceId: 2,
              isFloating: true,
              id: 5,
              layout: {
                posInScrollingLayout: [8]
              }
            },
            {
              workspaceId: 9,
              id: 6,
              layout: {
                posInScrollingLayout: [9]
              }
            }
          ];
    const snapshot = {
      ready: true,
      workspaces: [active],
      windows
    };
    compare(Workspace.columnOffset(snapshot, "A"), -1);
    compare(Workspace.columnOffset(snapshot, "B"), 0);
    active.activeWindowId = 5;
    compare(Workspace.columnOffset(snapshot, "A"), 0);
    compare(Workspace.columnOffset({
                                     ready: false
                                   }, "A"), 0);
  }

  function test_parallax() {
    compare(Workspace.parallaxActive(true, true, false), true);
    compare(Workspace.parallaxActive(false, true, false), false);
    compare(Workspace.parallaxActive(true, false, false), false);
    compare(Workspace.parallaxActive(true, true, true), false);
    const snapshot = {
      ready: true,
      workspaces: [
        {
          output: "A",
          isActive: true,
          id: 1,
          activeWindowId: 1
        }
      ],
      windows: [
        {
          workspaceId: 1,
          id: 1,
          layout: {
            posInScrollingLayout: [1]
          }
        },
        {
          workspaceId: 1,
          id: 2,
          layout: {
            posInScrollingLayout: [3]
          }
        }
      ]
    };
    compare(Workspace.parallaxOffset(true, snapshot, "A", 20, false), 20);
    compare(Workspace.parallaxOffset(true, snapshot, "A", 20, true), -20);
    compare(Workspace.parallaxOffset(false, null, "A", 20, true), 0);
    compare(Workspace.parallaxScale(true, 1.2, true, 40, -10), 1.5);
    compare(Workspace.parallaxScale(true, 1.2, false, 40, -10), 1.2);
    compare(Workspace.parallaxScale(true, 1.2, true, 0, -10), 1.2);
    compare(Workspace.parallaxScale(false, 1.2, true, 40, -10), 1);
    compare(Workspace.easing({
                               Linear: 0
                             }, "Linear", 6), 0);
    compare(Workspace.easing({
                               Linear: 0
                             }, "constructor", 6), 6);
  }

  function test_routeUpdates() {
    const screens = [
            {
              name: "A"
            },
            {
              name: "B"
            }
          ];
    compare(Workspace.activeKey(false, {
                                  A: "first"
                                }, "A"), "");
    compare(Workspace.activeKey(true, {
                                  A: "first"
                                }, "B"), "");
    compare(Workspace.activeKey(true, {
                                  A: "first"
                                }, "A"), "first");
    compare(Workspace.changedScreens(screens, {
                                       A: "first",
                                       B: "same"
                                     }, {
                                       B: "same"
                                     }), ["A"]);
    compare(Workspace.colorPaths(screens, {
                                   A: "/a",
                                   B: "/before"
                                 }, name => name === "A" ? "/a" : "/b"), {
              next: {
                A: "/a",
                B: "/b"
              },
              changed: ["B"]
            });
    compare(Workspace.activeEntries(true, {
                                      A: "work",
                                      B: "none"
                                    }, {
                                      work: {
                                        dark: "/a"
                                      }
                                    }), {
              A: {
                dark: "/a"
              }
            });
    compare(Workspace.activeEntries(false, {
                                      A: "work"
                                    }, {
                                      work: {
                                        dark: "/a"
                                      }
                                    }), {});
  }

  function test_reservations() {
    const targets = new Set(["A", "B", "C"]);
    const keys = Workspace.reserveWorkspaceTargets(targets, true, false, {
                                                     A: "work",
                                                     B: "other"
                                                   });
    compare(Array.from(targets), ["A", "B"]);
    compare(keys.A, "work");
    compare(keys.B, "other");
    compare(Workspace.reservationKey(keys, "A", "dark"), Workspace.reservationKey({
                                                                                    B: "work"
                                                                                  }, "B", "dark"));
    const restore = Workspace.reserveWorkspaceTargets(targets, true, true, {
                                                        A: "work"
                                                      });
    compare(Array.from(targets), ["A", "B"]);
    compare(Workspace.reservationKey(restore, "A", "dark"), '[["A"],"dark"]');
  }

  function test_requestTargets() {
    const selected = new Set(["A", "B"]);
    const partial = {
      A: "work"
    };
    const fallback = Workspace.requestTargets(selected, true, false, false, "unsupported", {});
    compare(fallback.reason, "");
    compare(fallback.targets, ["A", "B"]);
    compare(Object.keys(fallback.keys), []);
    for (const capability of ["supported", "unknown"]) {
      const rejected = Workspace.requestTargets(selected, true, false, false, capability, partial);
      compare(rejected.reason, "workspace-route-unavailable");
      compare(rejected.targets, []);
      compare(Object.keys(rejected.keys), []);
      const automatic = Workspace.requestTargets(selected, true, false, true, capability, partial);
      compare(automatic.reason, "");
      compare(automatic.targets, ["A"]);
      compare(automatic.keys.A, "work");
      const unrouted = Workspace.requestTargets(selected, true, false, true, capability, {});
      compare(unrouted.reason, "no-target");
      compare(unrouted.targets, []);
      compare(Object.keys(unrouted.keys), []);
    }
    const restore = Workspace.requestTargets(selected, true, true, false, "unknown", {});
    compare(restore.reason, "");
    compare(restore.targets, ["A", "B"]);
    compare(Object.keys(restore.keys), []);
    compare(Array.from(selected), ["A", "B"]);
  }

  function test_usesWorkspaceSlots() {
    for (const capability of ["supported", "unsupported", "unknown"])
      compare(Workspace.usesWorkspaceSlots(false, capability), false);
    compare(Workspace.usesWorkspaceSlots(true, "supported"), true);
    compare(Workspace.usesWorkspaceSlots(true, "unknown"), true);
    compare(Workspace.usesWorkspaceSlots(true, "unsupported"), false);
  }

  function test_unsupportedRotationTargetsOnlyOutputSlots() {
    const selected = new Set(["A", "B"]);
    for (const keys of [
           {},
           {
             A: "stale"
           }
         ]) {
      const automatic = Workspace.requestTargets(selected, true, false, true, "unsupported", keys);
      compare(automatic.reason, "");
      compare(automatic.targets, ["A", "B"]);
      compare(Object.keys(automatic.keys), []);
    }
  }

  function test_wallpaperSource() {
    const screens = [
            {
              name: "A"
            },
            {
              name: "B"
            }
          ];
    const outputs = {
      B: {
        dark: "/output-dark"
      }
    };
    compare(Selection.workspacePath({
                                      light: "/workspace-light",
                                      dark: "/workspace-dark"
                                    }, outputs, screens, "A", true, "/default"), "/workspace-dark");
    compare(Selection.workspacePath(null, outputs, screens, "A", true, "/default"), "/output-dark");
    compare(Selection.workspacePath(null, {}, screens, "A", false, "/default"), "/default");
    compare(Selection.colorWallpaper("A", true, false, {
                                       A: "first",
                                       B: "other"
                                     }, name => "desktop:" + name, (name, key) => name + ":" + key), "A:first");
    compare(Selection.colorWallpaper("B", true, true, {
                                       B: "other"
                                     }, name => "desktop:" + name, () => fail("used workspace")), "desktop:B");
    compare(Selection.colorWallpaper("B", false, false, {}, name => "desktop:" + name, () => fail("used workspace")), "desktop:B");
  }

  function test_themeDispatch() {
    compare(Selection.colorMonitor("B", [
                                     {
                                       name: "A"
                                     }
                                   ]), "B");
    compare(Selection.colorMonitor("", [
                                     {
                                       name: "A"
                                     }
                                   ]), "A");
    compare(Selection.colorMonitor(undefined, []), "");
    const calls = [];
    const refresh = {
      wallpaper: () => calls.push("wallpaper") + 10,
      templates: scheme => calls.push(scheme) + 10,
      scheme: () => calls.push("load scheme")
    };
    compare(Selection.refreshWallpaperTheme("B", "A", true, null, refresh), 0, "another monitor starts nothing");
    compare(calls, []);
    const loaded = {
      color: "red"
    };
    compare(Selection.refreshWallpaperTheme("A", "A", true, loaded, refresh), 11);
    compare(Selection.refreshWallpaperTheme("A", "A", false, loaded, refresh), 12);
    compare(Selection.refreshWallpaperTheme("A", "A", false, null, refresh), 0, "a scheme still has to load");
    compare(calls, ["wallpaper",
                    {
                      color: "red"
                    },
                    "load scheme"]);
  }
}
