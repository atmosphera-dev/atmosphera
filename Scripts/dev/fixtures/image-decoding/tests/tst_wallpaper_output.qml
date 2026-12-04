import QtQuick
import QtTest
import "../../../../../Helpers/WallpaperOutput.js" as WallpaperOutput
import "../../../../../Services/Plugins" as Plugins

TestCase {
  id: root
  name: "WallpaperOutput"

  Plugins.PluginWallpaperApi {
    id: facade
  }

  function cleanup() {
    facade.currentRoute = null;
    facade.snapshotRoute = null;
    facade.requestRoute = null;
  }

  function test_facadeReads() {
    compare(facade.current("DP-1"), "");
    compare(facade.snapshot(), {});
    facade.currentRoute = name => name === "DP-1" ? "pic" : undefined;
    facade.snapshotRoute = () => ({
      "DP-1": {
        light: "pic",
        dark: ""
      }
    });
    compare(facade.current("DP-1"), "pic");
    compare(facade.current("DP-2"), "");
    compare(facade.snapshot(), {
              "DP-1": {
                light: "pic",
                dark: ""
              }
            });
  }

  function test_facadeSettlement() {
    let results = [];
    function record(result) {
      results.push(result);
    }
    function drain() {
      let drained = false;
      Qt.callLater(() => drained = true);
      tryVerify(() => drained);
    }
    facade.request("missing", undefined, record);
    facade.requestRoute = () => false;
    facade.request("refused", undefined, record);
    compare(results, []);
    drain();
    compare(results, [
              {
                ok: false,
                reason: "refused"
              },
              {
                ok: false,
                reason: "refused"
              }
            ]);

    let settleLater;
    facade.requestRoute = (path, target, settle) => {
      compare(path, "accepted");
      compare(target, {
                screen: "DP-1"
              });
      settleLater = settle;
    };
    facade.request("accepted", {
                     screen: "DP-1"
                   }, record);
    settleLater({
                  ok: true,
                  reason: ""
                });
    settleLater({
                  ok: false,
                  reason: "duplicate"
                });
    drain();
    compare(results, [
              {
                ok: false,
                reason: "refused"
              },
              {
                ok: false,
                reason: "refused"
              },
              {
                ok: true,
                reason: ""
              }
            ]);
  }

  function test_forwardRequest() {
    let submitted = [];
    let results = [];
    function change(path, screen, slot, complete, retention, settled, automatic, scope) {
      submitted.push([path, screen, slot, complete, retention, automatic, scope]);
      settled({
                state: "ready",
                detail: {
                  code: "ignored"
                }
              });
      settled({
                state: "unavailable",
                detail: {
                  code: "invalid-image"
                }
              });
      settled({
                state: "cancelled"
              });
    }
    function settle(result) {
      results.push(result);
    }
    WallpaperOutput.forwardRequest(change, "pic", undefined, settle);
    WallpaperOutput.forwardRequest(change, "", {
                                     screen: "DP-2",
                                     slot: "dark",
                                     scope: "output"
                                   }, settle);
    compare(submitted, [["pic", undefined, undefined, null, null, false, undefined], ["", "DP-2", "dark", null, null, false, "output"]]);
    compare(results, [
              {
                ok: true,
                reason: ""
              },
              {
                ok: false,
                reason: "invalid-image"
              },
              {
                ok: false,
                reason: "cancelled"
              },
              {
                ok: true,
                reason: ""
              },
              {
                ok: false,
                reason: "invalid-image"
              },
              {
                ok: false,
                reason: "cancelled"
              }
            ]);
  }

  function test_snapshot() {
    const saved = {
      "DP-1": {
        light: "pic",
        dark: ""
      },
      disconnected: "legacy",
      blank: null
    };
    const copy = WallpaperOutput.snapshot(saved);
    compare(Object.keys(copy), ["DP-1", "disconnected", "blank"]);
    compare(copy["DP-1"], {
              light: "pic",
              dark: ""
            });
    compare(copy.disconnected, {
              light: "legacy",
              dark: "legacy"
            });
    compare(copy.blank, {
              light: "",
              dark: ""
            });
    copy["DP-1"].light = "changed";
    compare(saved["DP-1"].light, "pic");
  }

  function test_requestTarget() {
    compare(WallpaperOutput.invalidTarget(undefined, undefined, undefined), false);
    compare(WallpaperOutput.invalidTarget("output", "DP-2", "dark"), false);
    compare(WallpaperOutput.invalidTarget("output", "DP-2", "light"), false);
    compare(WallpaperOutput.invalidTarget("output", "", "dark"), true);
    compare(WallpaperOutput.invalidTarget("output", 3, "dark"), true);
    compare(WallpaperOutput.invalidTarget("output", "DP-2", undefined), true);
    compare(WallpaperOutput.invalidTarget("workspace", "DP-2", "dark"), true);
    compare(WallpaperOutput.clearsSlot(true, ""), true);
    compare(WallpaperOutput.clearsSlot(false, ""), false);
    compare(WallpaperOutput.clearsSlot(true, undefined), false);
    compare(WallpaperOutput.clearsSlot(true, "pic"), false);
  }

  function test_updatedEntry() {
    const saved = {
      light: "lightpic",
      dark: "darkpic"
    };
    compare(WallpaperOutput.updatedEntry(saved, "pic", "dark", true), {
              light: "pic",
              dark: "pic"
            });
    compare(WallpaperOutput.updatedEntry(saved, "", "dark", false), {
              light: "lightpic",
              dark: ""
            });
    compare(WallpaperOutput.updatedEntry(saved, "pic", "light", false), {
              light: "pic",
              dark: "darkpic"
            });
    compare(saved, {
              light: "lightpic",
              dark: "darkpic"
            });
    compare(WallpaperOutput.updatedEntry("legacy", "pic", "light", false), {
              light: "pic",
              dark: "legacy"
            });
  }

  function test_restoreNotice() {
    let notices = [];
    function emitChange(name, path) {
      notices.push([name, path]);
    }
    WallpaperOutput.notifyRestoredPath(emitChange, "DP-2", "old", "old");
    compare(notices, []);
    WallpaperOutput.notifyRestoredPath(emitChange, "DP-2", "old", "");
    WallpaperOutput.notifyRestoredPath(emitChange, "DP-2", "", "new");
    compare(notices, [["DP-2", ""], ["DP-2", "new"]]);
  }
}
