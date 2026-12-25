import QtQuick
import QtTest
import "../../../Helpers/TrayItems.js" as Tray

TestCase {
  id: root
  name: "TrayItems"

  readonly property int active: 1

  function item(id, tooltipTitle, status) {
    return {
      id: id,
      tooltipTitle: tooltipTitle || "",
      status: status ?? active
    };
  }

  function projected(items, settings, metadata) {
    const projection = Tray.project(items, Tray.policy(settings, metadata));
    return [projection.inline.map(entry => entry.id), projection.drawer.map(entry => entry.id)];
  }

  function test_rules_data() {
    return [
          {
            tag: "ignores case",
            title: "Steam",
            rule: "steam",
            matches: true
          },
          {
            tag: "whole name",
            title: "Steam Client",
            rule: "steam",
            matches: false
          },
          {
            tag: "wildcard",
            title: "Steam Client",
            rule: "st*client",
            matches: true
          },
          {
            tag: "other characters are literal",
            title: "a+b (c)",
            rule: "a+b (c)",
            matches: true
          },
          {
            tag: "a dot is a dot",
            title: "axb",
            rule: "a.b",
            matches: false
          },
          {
            tag: "empty name",
            title: "",
            rule: "*",
            matches: false
          },
          {
            tag: "not a rule",
            title: "a",
            rule: 7,
            matches: false
          }
        ];
  }

  function test_rules(data) {
    compare(Tray.matchesRule(data.title, data.rule), data.matches);
  }

  function test_title() {
    compare(Tray.title(item("id", "Tooltip")), "Tooltip");
    compare(Tray.title(item("id")), "id");
    compare(Tray.title(null), "");
  }

  function test_policy_defaults() {
    compare(Tray.policy({}, {
                          blacklist: ["a"],
                          pinned: ["b"],
                          drawerEnabled: false
                        }), {
              blacklist: ["a"],
              pinned: ["b"],
              drawerEnabled: false,
              hidePassive: true,
              colorizeIcons: false
            });
    compare(Tray.policy({
                          blacklist: ["x"],
                          drawerEnabled: true,
                          hidePassive: false
                        }, {
                          blacklist: ["a"],
                          drawerEnabled: false
                        }), {
              blacklist: ["x"],
              pinned: [],
              drawerEnabled: true,
              hidePassive: false,
              colorizeIcons: false
            });
  }

  // Every field that is not saved is worth what the registry says.
  function test_policy_follows_the_registry() {
    for (const registered of [true, false]) {
      const metadata = {
        drawerEnabled: registered,
        hidePassive: registered,
        colorizeIcons: registered
      };
      for (const key of Object.keys(metadata)) {
        compare(Tray.policy({}, metadata)[key], registered, key);
        compare(Tray.policy(null, metadata)[key], registered, key);
        compare(Tray.policy({
                              [key]: !registered
                            }, metadata)[key], !registered, key);
      }
    }
  }

  function test_projection() {
    const items = [item("pinned"), item("excluded"), item("quiet", "", 0), null, item("other")];
    const settings = {
      blacklist: ["excl*"],
      pinned: ["pinned", "excluded"]
    };
    compare(projected(items, settings), [["pinned"], ["other"]]);
    compare(projected(items, Object.assign({
                                             hidePassive: false
                                           }, settings)), [["pinned"], ["quiet", "other"]]);
    compare(projected(items, Object.assign({
                                             drawerEnabled: false
                                           }, settings)), [["pinned", "other"], []]);
    compare(projected(items, {}), [[], ["pinned", "excluded", "other"]]);
    compare(projected(null, {}), [[], []]);
  }

  function test_signature_follows_what_projection_reads() {
    const before = Tray.signature([item("a"), item("b")]);
    compare(Tray.signature([item("a"), item("b")]), before);
    verify(Tray.signature([item("a", "", 0), item("b")]) !== before);
    verify(Tray.signature([item("a", "Renamed"), item("b")]) !== before);
  }

  function test_same_items() {
    const a = item("a"), b = item("b");
    verify(Tray.sameItems([a, b], [a, b]));
    verify(!Tray.sameItems([a, b], [b, a]));
    verify(!Tray.sameItems([a], [a, b]));
    verify(!Tray.sameItems([a], [item("a")]));
  }

  function test_primary_action() {
    compare(Tray.primaryAction({
                                 onlyMenu: true
                               }), "menu");
    compare(Tray.primaryAction({
                                 onlyMenu: false
                               }), "activate");
  }

  function test_scroll_keeps_sign_and_axis() {
    const calls = [];
    const target = {
      scroll: (delta, horizontal) => calls.push([delta, horizontal])
    };
    Tray.scroll(target, Qt.point(0, 120));
    Tray.scroll(target, Qt.point(0, -120));
    Tray.scroll(target, Qt.point(-60, 0));
    Tray.scroll(target, Qt.point(0, 0));
    compare(calls, [[120, false], [-120, false], [-60, true]]);
  }
}
