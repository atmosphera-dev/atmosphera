import QtQuick
import QtTest
import "../../../Helpers/DesktopIdentity.js" as Identity

TestCase {
  id: root
  name: "DesktopIdentity"

  // Desktop entries as Quickshell answers them: by file name, then by StartupWMClass.
  QtObject {
    id: entries
    readonly property var browser: ({
                                      id: "zen-browser-bin",
                                      name: "Zen Browser"
                                    })
    function byId(id) {
      return id === browser.id ? browser : null;
    }
    function heuristicLookup(id) {
      return byId(id) || (id.toLowerCase() === "zen" ? browser : null);
    }
  }
  QtObject {
    id: failingEntries
    function byId(id) {
      throw new Error("not ready");
    }
    function heuristicLookup(id) {
      throw new Error("not ready");
    }
  }

  function resolver() {
    return Identity.resolver(entries);
  }

  function test_names() {
    compare(Identity.stripSuffix(" Org.App.desktop "), "Org.App");
    compare(Identity.normalize("Org.App.DESKTOP"), "org.app");
    compare(Identity.normalize(null), "");
    compare(Identity.resolve("zen", entries), "zen-browser-bin");
    compare(Identity.resolve("zen-browser-bin.desktop", entries), "zen-browser-bin");
    compare(Identity.resolve("unknown", entries), "unknown");
    compare(Identity.resolve("zen", failingEntries), "zen");
    compare(Identity.lookup("", entries), null);
    compare(Identity.displayName("zen", entries), "Zen Browser");
    compare(Identity.displayName("unknown", entries), "unknown");
  }

  function test_resolver_looks_up_once() {
    let lookups = 0;
    const counted = Identity.resolver({
                                        heuristicLookup: id => {
                                          lookups++;
                                          return null;
                                        },
                                        byId: id => null
                                      });
    compare(counted("app"), "app");
    compare(counted("app"), "app");
    compare(lookups, 1);
  }

  function test_same_app_data() {
    return [
          {
            tag: "case and suffix",
            a: "Foo",
            b: "foo.desktop",
            same: true
          },
          {
            tag: "alias and file name",
            a: "zen",
            b: "zen-browser-bin",
            same: true
          },
          {
            tag: "different apps",
            a: "zen",
            b: "foo",
            same: false
          },
          {
            tag: "missing IDs are not one app",
            a: "",
            b: "",
            same: false
          }
        ];
  }

  function test_same_app(data) {
    compare(Identity.sameApp(data.a, data.b, resolver()), data.same);
    compare(Identity.sameApp(data.b, data.a, resolver()), data.same);
  }

  function test_exact_pin_wins_over_alias() {
    compare(Identity.findPin(["zen-browser-bin", "zen"], "zen", resolver()), "zen");
    compare(Identity.findPin(["foo", "zen-browser-bin"], "zen", resolver()), "zen-browser-bin");
    compare(Identity.findPin(["zen"], "zen-browser-bin", resolver()), "zen");
    compare(Identity.findPin(["foo"], "zen", resolver()), "");
    compare(Identity.findPin(null, "zen", resolver()), "");
  }

  // A menu that offers Pin never unpins, and one that offers Unpin never pins.
  function test_label_and_action_agree_data() {
    return [["zen-browser-bin"], ["zen"], ["Zen-Browser-Bin.desktop"], ["foo"], [], ["zen", "zen-browser-bin"]].map(pins => ({
      tag: JSON.stringify(pins),
      pins: pins
    }));
  }

    function test_label_and_action_agree(data) {
    for (const appId of ["zen", "zen-browser-bin"]) {
    const before = Identity.isPinned(data.pins, appId, resolver());
    const after = Identity.togglePin(data.pins, appId, resolver());
    compare(Identity.isPinned(after, appId, resolver()), !before);
    compare(after.includes("foo"), data.pins.includes("foo"));
  }
  }

    function test_toggle_stores_the_desktop_file_name() {
    compare(Identity.togglePin(["foo"], "zen", resolver()), ["foo", "zen-browser-bin"]);
    compare(Identity.togglePin(["foo"], "", resolver()), ["foo"]);
  }

    function test_keep_at() {
    const pins = ["foo", "not-installed", "bar"];
    compare(Identity.keepAt(pins, "zen", 0, resolver()), ["zen-browser-bin", "foo", "not-installed", "bar"]);
    compare(Identity.keepAt(pins, "zen", 2, resolver()), ["foo", "not-installed", "zen-browser-bin", "bar"]);
    compare(Identity.keepAt(pins, "zen", 3, resolver()), ["foo", "not-installed", "bar", "zen-browser-bin"]);
    // A pin it has already moves, in both directions, under its stored name
    compare(Identity.keepAt(["zen", "foo", "bar"], "zen-browser-bin", 2, resolver()), ["foo", "zen", "bar"]);
    compare(Identity.keepAt(["foo", "bar", "zen"], "zen-browser-bin", 1, resolver()), ["foo", "zen", "bar"]);
    compare(Identity.keepAt(["foo"], "", 0, resolver()), ["foo"]);
    compare(Identity.keepAt(null, "foo", 0, resolver()), ["foo"]);
  }

    function test_remove_pin() {
    const pins = ["foo", "zen", "not-installed", "zen-browser-bin"];
    compare(Identity.removePin(pins, "zen-browser-bin", resolver()), ["foo", "not-installed"]);
    compare(Identity.removePin(pins, "Not-Installed.desktop", resolver()), ["foo", "zen", "zen-browser-bin"]);
    compare(Identity.removePin(pins, "", resolver()), pins);
    compare(Identity.removePin(null, "foo", resolver()), []);
    compare(pins.length, 4);
  }

    function test_order_keeps_every_pin_once() {
    const rows = [
    {
    appId: "zen"
  },
    {
    appId: "unpinned"
  },
    {
    appId: "zen"
  },
    {
    appId: "Foo"
  }
    ];
    compare(Identity.orderPins(["foo", "hidden", "zen-browser-bin"], rows, resolver()), ["zen-browser-bin", "foo", "hidden"]);
  }
  }
