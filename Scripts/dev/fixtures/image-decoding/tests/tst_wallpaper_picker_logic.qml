import QtQuick
import QtTest
import "../../../../../Helpers/WallpaperCarouselModel.js" as Carousel
import "../../../../../Helpers/WallpaperScan.js" as Scan
import "../../../../../Helpers/WallpaperSelection.js" as Selection

TestCase {
  name: "WallpaperPickerLogic"

  ListModel {
    id: model
  }

  function test_carouselRowsAndHighlight() {
    const a = "/pictures/first #%ü.png";
    const b = "/pictures/sub/first #%ü.png";
    const rows = Carousel.modelRows([
                                      {
                                        path: a
                                      },
                                      {
                                        path: b
                                      }
                                    ]);
    compare(rows[0], {
              filePath: a,
              fileUrl: "file:///pictures/first%20%23%25%C3%BC.png"
            });
    model.clear();
    model.append(rows[1]);
    model.append(rows[0]);
    compare(Carousel.highlightPath(model, 0, true), b);
    compare(Carousel.highlightPath(model, 0, false), "");
    compare(Carousel.highlightPath(model, -1, true), "");
    compare(Carousel.highlightPath(model, 2, true), "");
    compare(Carousel.pathIndex(model, a), 1);
    compare(Carousel.pathIndex(model, "/missing"), -1);
    compare(Carousel.focusIndex(model, a, 1), 0);
    compare(Carousel.focusIndex(model, a, 2), 1);
    compare(Carousel.focusIndex(model, "/missing", 2), 0);
    compare(Carousel.focusIndex(model, a, 0), -1);
  }

  function test_carouselRepeatCount() {
    compare(Carousel.rowCount(5, true, 400, 100), 10);
    compare(Carousel.rowCount(5, true, 0, 300), 15);
    compare(Carousel.rowCount(5, false, 0, 300), 5);
    compare(Carousel.rowCount(0, true, 0, 300), 0);
  }

  function test_carouselInput() {
    compare(Carousel.keyAction(Qt.Key_Escape, 0, false), "consume");
    compare(Carousel.keyAction(Qt.Key_Escape, -1, false), "close");
    compare(Carousel.keyAction(Qt.Key_H, -1, true), "previous");
    compare(Carousel.keyAction(Qt.Key_Right, -1, false), "next");
    compare(Carousel.keyAction(Qt.Key_Enter, -1, false), "pick");
    compare(Carousel.keyAction(Qt.Key_Home, -1, true), "");
    compare(Carousel.keyAction(Qt.Key_Home, -1, false), "first");
    compare(Carousel.keyAction(Qt.Key_End, -1, false), "last");
    compare(Carousel.keyAction(Qt.Key_Space, -1, true), "");
    compare(Carousel.listStep(0, 3, false, false), 0);
    compare(Carousel.listStep(0, 3, false, true), 2);
    compare(Carousel.listStep(1, 3, false, true), null);
    compare(Carousel.listStep(1, 3, true, false), null);
    compare(Carousel.listStep(2, 3, true, true), 0);
    compare(Carousel.listStep(2, 3, true, false), 2);
    compare(Carousel.holdIndex(false, 3, 1), 1);
    compare(Carousel.holdIndex(true, 3, 1), 3);
  }

  function test_carouselPresentation() {
    compare(Carousel.selectedScale(undefined), 1.08);
    compare(Carousel.selectedScale("1.4"), 1.4);
    compare(Carousel.selectedScale("140"), 1.4);
    compare(Carousel.distance(7, 1, true, 8), 2);
    compare(Carousel.distance(7, 1, false, 8), 6);
    compare(Carousel.duplicateOpacity(7, 0, true, 4, 8), 1);
    compare(Carousel.duplicateOpacity(3, 0, true, 4, 8), 0);
    compare(Carousel.duplicateOpacity(2, 0, true, 4, 8), 0);
    compare(Carousel.duplicateOpacity(6, 0, true, 4, 8), 1);
    compare(Carousel.duplicateOpacity(3, 0, false, 4, 8), 1);
    compare(Carousel.visualOffset(0, 7, true, 8, 1, true, -1, 60, 100), 30);
    compare(Carousel.visualOffset(7, 0, true, 8, 1, false, 0, 60, 100), -50);
    compare(Carousel.visualOffset(7, 0, true, 8, 1, false, 7, 60, 100), 0);
    compare(Carousel.visualOffset(7, 0, true, 8, 1, false, -1, 60, 100), 0);
    compare(Carousel.cardScale(true, false, false, 1, 1.2), 1.6);
    fuzzyCompare(Carousel.cardScale(false, true, false, 1, 1.2), 0.96, 0.0001);
    fuzzyCompare(Carousel.cardScale(false, false, true, 1, 1.2), 1.4, 0.0001);
    fuzzyCompare(Carousel.cardScale(false, false, false, 0.5, 1.2), 0.975, 0.0001);
    compare(Carousel.cardOpacity(true, false, false, 1, 1), 0);
    compare(Carousel.cardOpacity(false, true, false, 1, 1), 0);
    compare(Carousel.cardOpacity(false, false, true, 0.5, 0), 0);
    compare(Carousel.cardOpacity(false, false, true, 0.5, 1), 1);
    fuzzyCompare(Carousel.cardOpacity(false, false, false, 0.5, 1), 0.55, 0.0001);
  }

  function test_libraryEntryProjection() {
    const lists = {
      A: {
        files: ["/pool/b.png", "/pool/archive/a.png", "/pool-old/unrelated.png"],
        directories: ["/local/folder"]
      }
    };
    const pools = [
            {
              id: "plugin",
              dir: "/pool/"
            }
          ];
    const favorites = [
            {
              path: "/pool/archive/a.png"
            },
            {
              path: "/local/folder"
            }
          ];
    verify(Selection.isInside("/pool", "/pool"));
    verify(!Selection.isInside("/pool-old/unrelated.png", "/pool"));
    compare(Selection.listPaths(lists, "B"), []);
    compare(Selection.listPaths(lists, undefined), []);
    compare(Selection.libraryEntries(lists, "A", "plugin", true, "browse", pools, favorites), [
              {
                path: "/pool/archive/a.png",
                name: "a.png",
                isDirectory: false
              },
              {
                path: "/local/folder",
                name: "folder",
                isDirectory: true
              },
              {
                path: "/pool/b.png",
                name: "b.png",
                isDirectory: false
              }
            ]);
    compare(Selection.libraryEntries(lists, "A", "not-found", true, "recursive", pools, favorites).map(item => item.path), ["/pool/archive/a.png", "/pool/b.png", "/pool-old/unrelated.png"]);
    compare(Selection.libraryEntries(lists, "B", "plugin", true, "browse", pools, favorites), []);
  }

  function test_libraryNavigationAndCurrentPath() {
    compare(Selection.browsePath("/wall/nested", "/wall"), "/wall/nested");
    compare(Selection.browsePath("/wall-old/nested", "/wall"), "/wall");
    compare(Selection.parentBrowsePath("/wall/a/b/", "/wall"), "/wall/a");
    compare(Selection.parentBrowsePath("/wall", "/wall"), null);
    compare(Selection.parentBrowsePath("/child", "/"), "/");
    verify(!Selection.canBrowse("", "/wall/a", "/wall"));
    verify(!Selection.canBrowse("A", "/wall-old", "/wall"));
    verify(Selection.canBrowse("A", "/wall/a", "/wall"));
    function getPath(screen, slot) {
      return screen + ":" + slot;
    }
    compare(Selection.currentPath("A", undefined, true, getPath), "A:dark");
    compare(Selection.currentPath("A", "light", true, getPath), "A:light");
    // This is a lookup, not the strict slot normalization used by apply().
    compare(Selection.currentPath("A", "", true, getPath), "A:");
  }

  function test_scanFanoutAndPublication() {
    const pools = [
            {
              source: "plugin",
              dir: "/pool"
            },
            {
              source: "main",
              dir: "/other"
            }
          ];
    compare(Scan.plan("browse", "/root", "/root/child", pools), {
              browseDirectory: "/root/child",
              directories: [
                {
                  path: "/root/child",
                  recursive: false
                },
                {
                  path: "/pool",
                  recursive: false
                }
              ]
            });
    compare(Scan.plan("recursive", "/root", "", pools), {
              browseDirectory: "",
              directories: [
                {
                  path: "/root",
                  recursive: true
                },
                {
                  path: "/pool",
                  recursive: false
                }
              ]
            });
    compare(Scan.directoryPaths("/root/a\0/root/.private\0/root/b\0", false), ["/root/a", "/root/b"]);
    compare(Scan.directoryPaths("/root/.private\0", true), ["/root/.private"]);
    const lists = {
      A: {
        files: ["old"]
      },
      B: {
        files: ["untouched"]
      }
    };
    const published = Scan.publishedLists(lists, "A", ["new"], ["dir"]);
    compare(lists.A.files, ["old"]);
    compare(published, {
              A: {
                files: ["new"],
                directories: ["dir"]
              },
              B: {
                files: ["untouched"]
              }
            });
    compare(Scan.retainScreens(published, [
                                 {
                                   name: "B"
                                 },
                                 {
                                   name: "new"
                                 }
                               ]), {
              B: {
                files: ["untouched"]
              }
            });
  }

  function test_pickerSelectionAndResults() {
    const calls = [];
    let allScreens = true;
    const library = {
      setBrowsePath: function (screen, path) {
        calls.push(["browse", screen, path]);
      },
      applyManual: function (entry, screen, options) {
        return Selection.applyManual(library, entry, screen, allScreens, options);
      },
      apply: function (entry, target) {
        calls.push(["apply", entry, target]);
      }
    };
    Selection.pickGalleryItem(library, "/dir", true, "A", "dark");
    allScreens = false;
    Selection.pickGalleryItem(library, "/one.png", false, "A", "light");
    allScreens = true;
    Selection.pickGalleryItem(library, "/two.png", false, "A", "dark");
    compare(calls[0], ["browse", "A", "/dir"]);
    compare(calls[1][1], {
              path: "/one.png",
              name: "one.png",
              isDirectory: false
            });
    compare(calls[1][2], {
              screenName: "A",
              appearance: "light"
            });
    compare(calls[2][2].screenName, undefined);
    compare(calls[2][2].appearance, "dark");

    function downloaded(id, path) {
      calls.push(["downloaded", id, path]);
    }
    Selection.notifyDownload(false, "id", undefined, downloaded);
    compare(calls.length, 3);
    Selection.notifyDownload(true, "id", {
                               originalPath: "/retained.jpg"
                             }, downloaded);
    compare(calls[3], ["downloaded", "id", "/retained.jpg"]);
  }

  function test_manualScopeCannotBeOverriddenByPickerOptions() {
    const calls = [];
    const library = {
      apply: function (entry, target) {
        calls.push(target);
        return "ticket";
      }
    };
    const entry = Selection.entry("/wallpaper.png");
    const options = {
      screenName: "B",
      restoreFavoriteTheme: false
    };
    compare(Selection.applyManual(library, entry, "", false, options), null);
    compare(calls.length, 0);
    compare(Selection.applyManual(library, entry, "A", false, options), "ticket");
    compare(Selection.applyManual(library, entry, "A", true, options), "ticket");
    compare(calls[0].screenName, "A");
    compare(calls[1].screenName, undefined);
    compare(calls[0].restoreFavoriteTheme, false);
    compare(calls[1].restoreFavoriteTheme, false);
    compare(options.screenName, "B");
  }

  function test_wizardPreviewSettlement() {
    compare(Selection.previewOutcome(2, 3, "/stale", true, undefined), null);
    compare(Selection.previewOutcome(3, 3, "/ready", true, undefined), {
              state: "ready",
              reason: "",
              cachedPath: "/ready"
            });
    compare(Selection.previewOutcome(3, 3, "", false, {
                                       reason: "corrupt"
                                     }), {
              state: "unavailable",
              reason: "corrupt",
              cachedPath: null
            });
    compare(Selection.previewState("/file", true), "loading");
    compare(Selection.previewState("/file", false), "idle");
    compare(Selection.previewState("", true), "idle");
  }
}
