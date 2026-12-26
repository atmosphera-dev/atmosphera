import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.ControlCenter
import qs.Modules.Panels.Settings.Tabs.Region
import qs.Modules.Panels.Settings.Tabs.SessionMenu
import qs.Scripts.dev.fixtures
import qs.Widgets

// The three pages that edit a saved list row by row, on lists that hold a row
// they don't know and lack one they offer.
ShellRoot {
  id: root

  readonly property var paths: ({
                                  cards: ["controlCenter", "cards"],
                                  calendar: ["calendar", "cards"],
                                  session: ["sessionMenu", "powerOptions"]
                                })
  property var opened: ({})
  property var dialog: null

  SettingsBootstrap {}

  FloatingWindow {
    implicitWidth: 900
    implicitHeight: 900
    Loader {
      id: pages
      active: false
      sourceComponent: Item {
        property alias cards: cards
        property alias calendar: calendar
        property alias session: session
        width: 900
        height: 900
        ControlCenterTab {
          id: cards
          width: 900
        }
        ClockPanelSubTab {
          id: calendar
          y: 300
          width: 900
        }
        SessionMenuTab {
          id: session
          y: 600
          width: 900
        }
      }
    }
  }

  Loader {
    active: Settings.isLoaded
    onLoaded: steps.start(root.plan())
    sourceComponent: Item {}
  }

  FixtureSteps {
    id: steps
  }

  function saved(name: string): var {
    const [group, key] = paths[name];
    return JSON.parse(JSON.stringify(Settings.data[group][key]));
  }

  function same(actual: var, expected: var): bool {
    // The order of a row's fields says nothing
    const ordered = list => JSON.stringify(list.map(row => typeof row === "object" ? Object.keys(row).sort().map(key => [key, row[key]]) : row));
    return ordered(actual) === ordered(expected);
  }

  // The rows of the control itself, not of the page's model
  function rows(page: string): var {
    return reorder(page).model.map(row => row.id + (row.enabled ? " on" : " off"));
  }

  function reorder(page: string): var {
    return find(pages.item[page], item => item.toggleItem !== undefined && item.moveItem !== undefined);
  }

  function find(item: var, matches: var): var {
    if (matches(item))
      return item;
    for (const child of item.children ?? []) {
      const found = find(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function at(page: string, id: string): int {
    return reorder(page).model.findIndex(row => row.id === id);
  }

  function entry(action: string): int {
    return pages.item.session.entriesModel.findIndex(row => row.id === action);
  }

  function keys(): string {
    return saved("session").map(row => row.action + "=" + row.keybind).join(" ");
  }

  function step(name: string, act: var, until: var, detail: var): var {
    return {
      name: name,
      act: act,
      until: until,
      detail: detail
    };
  }

  function plan(): var {
    const cards = () => saved("cards");
    const calendar = () => saved("calendar");
    const session = () => saved("session");
    return [
          {
            name: "opening the pages writes nothing",
            act: () => {
              opened = {
                cards: cards(),
                calendar: calendar(),
                session: session()
              };
              pages.active = true;
            },
            settle: 10,
            until: () => pages.item && same(cards(), opened.cards) && same(calendar(), opened.calendar) && same(session(), opened.session) && ["cards", "calendar", "session"].every(name => Settings.store.info(paths[name]).latestInput === "0"),
            detail: () => [cards(), calendar(), session()]
  },
  step("a row the list lacks is shown as off, one the page lacks isn't shown", null, () => same(rows("cards"), ["weather-card on", "profile-card on", "audio-card off", "media-sysmon-card on", "shortcuts-card off", "brightness-card off"]), () => rows("cards")), step("one click changes one row", () => reorder("cards").toggleItem(at("cards", "audio-card")), ()
  => same(cards(), [
  {
    id: "weather-card",
    enabled: true
  },
  {
  id: "plugin:other",
  enabled: true,
  note: "theirs"
},
{
  id: "profile-card",
  enabled: true
},
{
  id: "audio-card",
  enabled: true,
  note: "mine"
},
{
  id: "media-sysmon-card",
  enabled: true
}
]) && rows("cards").includes("audio-card on"), cards), step("a change from elsewhere shows on the open page", () => {
  Settings.data.controlCenter.cards = [
        {
          id: "media-sysmon-card",
          enabled: false
        },
        {
          id: "plugin:other",
          enabled: true
        },
        {
          id: "audio-card",
          enabled: true
        },
        {
          id: "weather-card",
          enabled: true
        }
      ];
}, () => rows("cards").slice(0, 3).join() === "media-sysmon-card off,audio-card on,weather-card on", () => rows("cards")), step("and the next click keeps it", () => reorder("cards").toggleItem(at("cards", "media-sysmon-card")), () => cards().map(row => row.id + row.enabled).join() === "media-sysmon-cardtrue,plugin:othertrue,audio-cardtrue,weather-cardtrue",
cards), step("two quick clicks both count", () => {
  reorder("cards").toggleItem(at("cards", "media-sysmon-card"));
  reorder("cards").toggleItem(at("cards", "audio-card"));
}, () => cards().map(row => row.enabled).join() === "false,true,false,true", cards), step("a dragged card passes the row the page doesn't know", () => reorder("cards").moveItem(at("cards", "media-sysmon-card"), at("cards", "audio-card")), () => cards().map(row => row.id).join() === "plugin:other,audio-card,media-sysmon-card,weather-card", cards), step(
                                                                                                                                                                                                                                                                                                                                                               "a card the list lacked is added alone",
                                                                                                                                                                                                                                                                                                                                                               () => reorder(
                                                                                                                                                                                                                                                                                                                                                                       "cards").toggleItem(
                                                                                                                                                                                                                                                                                                                                                                       at("cards",
                                                                                                                                                                                                                                                                                                                                                                          "brightness-card")),
                                                                                                                                                                                                                                                                                                                                                               () => same(
                                                                                                                                                                                                                                                                                                                                                                       cards().slice(
                                                                                                                                                                                                                                                                                                                                                                         4), [
                                                                                                                                                                                                                                                                                                                                                                         {
                                                                                                                                                                                                                                                                                                                                                                           id: "brightness-card",
                                                                                                                                                                                                                                                                                                                                                                           enabled: true
                                                                                                                                                                                                                                                                                                                                                                         }
                                                                                                                                                                                                                                                                                                                                                                       ]), cards),
step("a required card that is off can be switched on", () => reorder("cards").toggleItem(at("cards", "profile-card")), () => cards().some(row => row.id === "profile-card" && row.enabled) && reorder("cards").model.find(row => row.id === "profile-card").required, cards),
{
  name: "turning weather off hides the card without changing the lists",
  act: () => {
    opened = {
      cards: cards(),
      calendar: calendar()
    };
    Settings.data.location.weatherEnabled = false;
  },
  settle: 10,
  until: () => rows("cards").includes("weather-card off") && rows("calendar").includes("weather-card off") && same(cards(), opened.cards) && same(calendar(), opened.calendar),
  detail: () => [rows("cards"), cards(), calendar()]
},
step("a click meanwhile keeps the weather card", () => reorder("calendar").toggleItem(at("calendar", "calendar-month-card")), () => same(calendar(), [
                                                                                                                                           {
                                                                                                                                             id: "weather-card",
                                                                                                                                             enabled: true
                                                                                                                                           },
                                                                                                                                           {
                                                                                                                                             id: "calendar-month-card",
                                                                                                                                             enabled: true
                                                                                                                                           },
                                                                                                                                           {
                                                                                                                                             id: "plugin:agenda",
                                                                                                                                             enabled: true
                                                                                                                                           },
                                                                                                                                           {
                                                                                                                                             id: "calendar-header-card",
                                                                                                                                             enabled: true
                                                                                                                                           }
                                                                                                                                         ]), calendar), step("weather on shows it again", () => Settings.data.location.weatherEnabled = true, () => rows("cards").includes("weather-card on") && rows("calendar").includes("weather-card on"), () => rows("calendar")), step(
                                                                                                                                                                                                                                                                                                                                                                          "a session command changes only its field",
                                                                                                                                                                                                                                                                                                                                                                          () => pages.item.session.updateEntry(
                                                                                                                                                                                                                                                                                                                                                                                  entry("suspend"),
                                                                                                                                                                                                                                                                                                                                                                                  {
                                                                                                                                                                                                                                                                                                                                                                                    command: "my-suspend"
                                                                                                                                                                                                                                                                                                                                                                                  }), () => same(
                                                                                                                                                                                                                                                                                                                                                                                              session(),
                                                                                                                                                                                                                                                                                                                                                                                              [
                                                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                                                  action: "lock",
                                                                                                                                                                                                                                                                                                                                                                                                  enabled: true,
                                                                                                                                                                                                                                                                                                                                                                                                  keybind: "1"
                                                                                                                                                                                                                                                                                                                                                                                                },
                                                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                                                  action: "plugin:nap",
                                                                                                                                                                                                                                                                                                                                                                                                  enabled: true,
                                                                                                                                                                                                                                                                                                                                                                                                  keybind: "9",
                                                                                                                                                                                                                                                                                                                                                                                                  command: "nap"
                                                                                                                                                                                                                                                                                                                                                                                                },
                                                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                                                  action: "suspend",
                                                                                                                                                                                                                                                                                                                                                                                                  enabled: true,
                                                                                                                                                                                                                                                                                                                                                                                                  keybind: "Ctrl+S",
                                                                                                                                                                                                                                                                                                                                                                                                  command: "my-suspend"
                                                                                                                                                                                                                                                                                                                                                                                                },
                                                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                                                  action: "reboot",
                                                                                                                                                                                                                                                                                                                                                                                                  enabled: true,
                                                                                                                                                                                                                                                                                                                                                                                                  keybind: "3",
                                                                                                                                                                                                                                                                                                                                                                                                  note: "mine"
                                                                                                                                                                                                                                                                                                                                                                                                },
                                                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                                                  action: "logout",
                                                                                                                                                                                                                                                                                                                                                                                                  enabled: false,
                                                                                                                                                                                                                                                                                                                                                                                                  keybind: ""
                                                                                                                                                                                                                                                                                                                                                                                                }
                                                                                                                                                                                                                                                                                                                                                                                              ]), session),
step("switching an action off renumbers the ones after it", () => pages.item.session.updateEntry(entry("lock"), {
                                                                                                   enabled: false
                                                                                                 }), () => keys() === "lock= plugin:nap=9 suspend=Ctrl+S reboot=2 logout=", keys), step("moving one renumbers too", () => {
                                                                                                   pages.item.session.updateEntry(entry("logout"), {
                                                                                                                                    enabled: true
                                                                                                                                  });
                                                                                                   pages.item.session.reorderEntries(entry("logout"), entry("lock"));
                                                                                                 }, () => keys() === "logout=1 lock= plugin:nap=9 suspend=Ctrl+S reboot=3", keys), step("an open entry follows its row", () => {
                                                                                                   pages.item.session.openEntrySettingsDialog(entry("reboot"));
                                                                                                   dialog = pages.item.session._activeDialog;
                                                                                                   Settings.data.sessionMenu.powerOptions = session().slice(1);
                                                                                                 }, () => dialog.entryIndex === 3, () => dialog.entryIndex), step("and edits that row", () => dialog.updateEntryProperties(dialog.entryIndex, {
                                                                                                                                                                                                                             command: "my-reboot"
                                                                                                                                                                                                                           }), () => session()[3].command === "my-reboot" && session()[3].note === "mine" && session().filter(row => row.command
                                                                                                                                                                                                                                                                                                                                     === "my-reboot").length === 1,
                                                                                                                                                                                                                           session), step("an entry the list lacks is saved once", () => {
                                                                                                                                                                                                                             dialog.close();
                                                                                                                                                                                                                             pages.item.session.openEntrySettingsDialog(entry("hibernate"));
                                                                                                                                                                                                                             dialog = pages.item.session._activeDialog;
                                                                                                                                                                                                                             for (const text of ["a", "ab", "abc"])
                                                                                                                                                                                                                               dialog.updateEntryProperties(dialog.entryIndex, {
                                                                                                                                                                                                                                                              command: text
                                                                                                                                                                                                                                                            });
                                                                                                                                                                                                                           }, () => same(session().slice(4), [
                                                                                                                                                                                                                                           {
                                                                                                                                                                                                                                             action: "hibernate",
                                                                                                                                                                                                                                             enabled: false,
                                                                                                                                                                                                                                             countdownEnabled: true,
                                                                                                                                                                                                                                             command: "abc",
                                                                                                                                                                                                                                             keybind: ""
                                                                                                                                                                                                                                           }
                                                                                                                                                                                                                                         ]), session), step("a click still counts when the page closes", () => {
                                                                                                                                                                                                                                           pages.item.session.updateEntry(entry("suspend"), {
                                                                                                                                                                                                                                                                            enabled: false
                                                                                                                                                                                                                                                                          });
                                                                                                                                                                                                                                           pages.item.session.updateEntry(entry("hibernate"), {
                                                                                                                                                                                                                                                                            enabled: true
                                                                                                                                                                                                                                                                          });
                                                                                                                                                                                                                                           pages.active = false;
                                                                                                                                                                                                                                         }, () => session().find(row => row.action === "hibernate").enabled && !session().find(row => row.action === "suspend").enabled,
                                                                                                                                                                                                                                         session)];
}
}
