import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Scripts.dev.fixtures

// Both real pill orientations: a reveal that interrupts a hide must win.
ShellRoot {
  id: root

  property var events: []
  property real fullLength: 0

  SettingsBootstrap {}

  Loader {
    id: shell
    active: Settings.isLoaded
    onLoaded: root.begin()
    sourceComponent: PanelWindow {
      id: panel
      property alias horizontal: horizontalPill
      property alias vertical: verticalPill
      anchors.top: true
      anchors.left: true
      implicitWidth: 400
      implicitHeight: 200
      screen: Quickshell.screens[0] ?? null

      Item {
        width: 200
        height: 32
        BarPillHorizontal {
          id: horizontalPill
          screen: panel.screen
          icon: "settings"
          text: "Horizontal"
          onShown: root.events = root.events.concat("shown")
          onHidden: root.events = root.events.concat("hidden")
        }
      }
      Item {
        x: 300
        width: 32
        height: 200
        BarPillVertical {
          id: verticalPill
          screen: panel.screen
          icon: "settings"
          text: "42"
          onShown: root.events = root.events.concat("shown")
          onHidden: root.events = root.events.concat("hidden")
        }
      }
    }
  }

  FixtureSteps {
    id: steps
  }

  function pillSteps(label: string, pill: var, length: var): var {
    function open(expected) {
      return pill.revealed && length() === fullLength && JSON.stringify(events) === JSON.stringify(expected);
    }
    function closed(expected) {
      return !pill.revealed && JSON.stringify(events) === JSON.stringify(expected);
    }
    function reset(action) {
      return () => {
        events = [];
        action();
      };
    }
    const detail = () => ({
      revealed: pill.revealed,
      length: length(),
      full: fullLength,
      events: events
    });
    return [
          {
            name: "opens",
            act: reset(() => pill.show()),
            settle: 30,
            until: () => {
              fullLength = length();
              return open(["shown"]);
            }
          },
          {
            name: "is part-way through a hide",
            act: reset(() => pill.hide()),
            until: () => length() < fullLength && pill.revealed
          },
          {
            name: "show during a hide reopens it without reporting a hide",
            act: () => pill.show(),
            settle: 30,
            until: () => open(["shown"])
          },
          {
            name: "so does hovering during a hide",
            act: reset(() => {
              pill.hide();
              pill.showDelayed();
            }),
            settle: 30,
            until: () => open(["shown"])
          },
          {
            name: "an uninterrupted hide reports it once",
            act: reset(() => pill.hide()),
            settle: 30,
            until: () => closed(["hidden"])
          },
          {
            name: "forcing it open during a hide locks it fully open",
            act: () => {
              pill.show();
              pill.forceOpen = true;
              pill.forceOpen = false;
              events = [];
              pill.forceOpen = true;
            },
            settle: 30,
            until: () => open(["shown"])
          },
          {
            name: "ending that hides it once",
            act: reset(() => pill.forceOpen = false),
            settle: 30,
            until: () => closed(["hidden"])
          },
          {
            name: "a pill set to hide itself does so after an interrupted hide",
            act: () => {
              pill.autoHide = true;
              pill.show();
              pill.hide();
              events = [];
              pill.show();
            },
            until: () => closed(["shown", "hidden"])
          },
          {
            name: "opens and hides without animations",
            act: () => {
              pill.autoHide = false;
              Settings.data.general.animationDisabled = true;
              events = [];
              pill.show();
              if (!pill.revealed)
                throw new Error("did not open");
              pill.hide();
            },
            settle: 5,
            until: () => {
              const passed = closed(["shown", "hidden"]);
              Settings.data.general.animationDisabled = false;
              return passed;
            }
          }
        ].map(step => Object.assign({}, step, {
                                      name: label + ": " + step.name,
                                      detail: detail
                                    }));
  }

  function begin(): void {
    const horizontal = shell.item.horizontal;
    const vertical = shell.item.vertical;
    steps.start(pillSteps("horizontal", horizontal, () => horizontal.contentWidth).concat(pillSteps("vertical", vertical, () => vertical.contentHeight)));
  }
}
