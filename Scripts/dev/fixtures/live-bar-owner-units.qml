import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Plugins
import qs.Services.UI

// BarService's records for bar windows, without real surfaces.
ShellRoot {
  id: root

  component FakeBar: QtObject {
    property bool visible: true
    property string barPosition: "top"
    property real barHeight: 32
    property var widgetLayout: null
    property QtObject screen: null
  }

  FakeBar {
    id: first
    screen: QtObject {
      readonly property string name: "first"
    }
  }
  FakeBar {
    id: second
    screen: QtObject {
      readonly property string name: "second"
    }
  }
  FakeBar {
    id: replacement
    barPosition: "left"
    screen: QtObject {
      readonly property string name: "first"
    }
  }
  FakeBar {
    id: unplaced
  }

  property int firstToken: 0
  property int secondToken: 0
  property int replacementToken: 0
  property var hoverEvents: []
  property var depths: []

  Connections {
    target: BarService
    function onBarHoverStateChanged(token, hovered) {
      root.hoverEvents = root.hoverEvents.concat([[token, hovered]]);
    }
  }

  function hidden(): string {
    return JSON.stringify([firstToken, secondToken].map(token => BarService.barState(token)?.hidden ?? null));
  }

  // Which bars the user sees
  function out(): string {
    return JSON.stringify([["first", firstToken], ["second", secondToken]].map(([name, token]) => BarService.isBarAllowed(name) && BarService.barState(token)?.hidden === false));
  }

  function modes(): string {
    return [firstToken, secondToken].map(token => BarService.barState(token)?.mode ?? "").join(",");
  }

  function setMode(name: string, mode: string): void {
    Settings.setScreenOverride(name, "displayMode", mode);
  }

  // Toggle twice and check both what the first one leaves and what the second one does
  function toggleTwice(between: string, after: string): void {
    BarService.toggleVisibility();
    if (out() !== between)
      throw new Error("the first toggle left " + out());
    BarService.toggleVisibility();
    if (out() !== after)
      throw new Error("the second toggle left " + out());
  }

  FixtureSteps {
    id: steps
  }

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: Item {
      Component.onCompleted: root.begin()
    }
  }

  function begin(): void {
    steps.start([
                  {
                    name: "a window without an output owns no bar",
                    until: () => BarService.registerBarContentWindow(unplaced) === 0
                  },
                  {
                    name: "auto-hide bars are hidden as soon as they register",
                    act: () => {
                      firstToken = BarService.registerBarContentWindow(first);
                      secondToken = BarService.registerBarContentWindow(second);
                    },
                    until: () => firstToken && secondToken && firstToken !== secondToken && hidden() === "[true,true]",
                    detail: hidden
                  },
                  {
                    name: "registering the same window again keeps its bar",
                    until: () => BarService.registerBarContentWindow(first) === firstToken && BarService.barTokenForScreen("first") === firstToken
                  },
                  {
                    name: "show reveals bars the pointer never reached",
                    act: () => BarService.show(),
                    until: () => hidden() === "[false,false]",
                    detail: hidden
                  },
                  {
                    name: "hide hides them without turning the bar off",
                    act: () => BarService.hide(),
                    until: () => hidden() === "[true,true]" && BarService.isVisible,
                    detail: hidden
                  },
                  {
                    name: "toggle shows, then hides, when one bar is shown",
                    act: () => {
                      BarService.toggleVisibility();
                      BarService.setBarHidden(secondToken, true);
                      BarService.toggleVisibility();
                    },
                    until: () => hidden() === "[true,true]" && BarService.isVisible,
                    detail: hidden
                  },
                  {
                    name: "peek starts the hide delay only for bars without hover",
                    act: () => {
                      BarService.setBarHovered(secondToken, true);
                      hoverEvents = [];
                      BarService.peek();
                    },
                    until: () => hidden() === "[false,false]" && JSON.stringify(hoverEvents) === JSON.stringify([[firstToken, false]]),
                    detail: () => hoverEvents
                  },
                  {
                    name: "an unrelated override leaves shown bars shown",
                    act: () => Settings.setScreenOverride("first", "density", "compact"),
                    settle: 5,
                    until: () => Settings.getBarDensityForScreen("first") === "compact" && hidden() === "[false,false]",
                    detail: hidden
                  },
                  {
                    name: "leaving auto-hide shows a hidden bar",
                    act: () => {
                      BarService.hide();
                      Settings.setScreenOverride("second", "displayMode", "always_visible");
                    },
                    until: () => hidden() === "[true,false]",
                    detail: hidden
                  },
                  {
                    name: "mixed modes: show shows every bar",
                    act: () => BarService.show(),
                    until: () => out() === "[true,true]",
                    detail: out
                  },
                  {
                    name: "mixed modes: hide hides every bar and leaves hover reveal available",
                    act: () => BarService.hide(),
                    until: () => out() === "[false,false]" && BarService.isBarAllowed("first") && !BarService.isBarAllowed("second") && BarService.anyBarTurnedOn,
                    detail: out
                  },
                  {
                    name: "mixed modes: with every bar hidden, toggling twice shows and hides them",
                    act: () => toggleTwice("[true,true]", "[false,false]"),
                    until: () => out() === "[false,false]",
                    detail: out
                  },
                  {
                    name: "mixed modes: with every bar out, toggling twice hides and shows them",
                    act: () => {
                      BarService.show();
                      toggleTwice("[false,false]", "[true,true]");
                    },
                    until: () => out() === "[true,true]",
                    detail: out
                  },
                  {
                    name: "mixed modes: toggling twice brings back only the bar that was out",
                    act: () => {
                      BarService.setBarHidden(firstToken, true);
                      toggleTwice("[false,false]", "[false,true]");
                    },
                    until: () => out() === "[false,true]",
                    detail: out
                  },
                  {
                    name: "mixed modes: a command after a toggle makes the next one show every bar",
                    act: () => {
                      BarService.toggleVisibility();
                      BarService.hide();
                      BarService.toggleVisibility();
                    },
                    until: () => out() === "[true,true]",
                    detail: out
                  },
                  {
                    name: "mixed modes: a switched bar that starts to auto-hide after a toggle",
                    act: () => {
                      BarService.show();
                      BarService.toggleVisibility();
                      setMode("second", "auto_hide");
                    },
                    until: () => modes() === "auto_hide,auto_hide" && out() === "[false,false]",
                    detail: () => [modes(), out()]
  },
                {
                  name: "comes back with the others on the next one",
                  act: () => BarService.toggleVisibility(),
                  until: () => out() === "[true,true]",
                  detail: out
                },
                {
                  name: "and is a switched bar again",
                  act: () => setMode("second", "always_visible"),
                  until: () => modes() === "auto_hide,always_visible",
                  detail: modes
                },
                {
                  name: "mixed modes: every bar is out again",
                  act: () => BarService.show(),
                  until: () => out() === "[true,true]",
                  detail: out
                },
                {
                  name: "entering auto-hide hides a shown bar",
                  act: () => {
                    BarService.setBarHidden(firstToken, true);
                    Settings.setScreenOverride("second", "displayMode", "auto_hide");
                  },
                  until: () => hidden() === "[true,true]",
                  detail: hidden
                },
                {
                  name: "one bar leaves auto-hide",
                  act: () => setMode("first", "always_visible"),
                  until: () => modes() === "always_visible,auto_hide",
                  detail: modes
                },
                {
                  name: "with both always visible, both are out",
                  act: () => setMode("second", "always_visible"),
                  until: () => modes() === "always_visible,always_visible" && out() === "[true,true]",
                  detail: () => [modes(), out()]
  },
                ...["non_exclusive", "auto_hide", "always_visible"].map(mode => ({
                  name: mode + (mode === "always_visible" ? " reserves the bar's space" : " reserves nothing, on that output alone"),
                  act: () => setMode("first", mode),
                  until: () => modes() === mode + ",always_visible" && BarService.reservesSpace("first") === (mode === "always_visible") && BarService.reservesSpace("second"),
                  detail: () => [modes(), BarService.reservesSpace("first"), BarService.reservesSpace("second")]
  })),
    {
      name: "bars that are turned off reserve nothing",
      act: () => {
        BarService.hide();
        if (BarService.reservesSpace("first") || BarService.reservesSpace("second"))
          throw new Error("space for a bar that is off");
        BarService.show();
      },
      until: () => BarService.reservesSpace("first") && BarService.reservesSpace("second") && !BarService.reservesSpace(""),
      detail: () => [BarService.reservesSpace("first"), BarService.reservesSpace("second")]
    },
    {
      name: "a bar reaches as far as it is high, and a floating one its margin more",
      act: () => {
        const bar = Settings.data.bar;
        bar.marginVertical = 6;
        bar.marginHorizontal = 11;
        depths = ["simple", "framed", "floating"].map(type => {
          bar.barType = type;
          return BarService.barDepth("first") - Style.getBarHeightForScreen("first");
        });
        Settings.setScreenOverride("first", "position", "left");
      },
      until: () => Settings.getBarPositionForScreen("first") === "left" && JSON.stringify(depths) === "[0,0,6]" && BarService.barDepth("first") - Style.getBarHeightForScreen("first") === 11,
      detail: () => [depths, BarService.barDepth("first"), Style.getBarHeightForScreen("first")]
    },
    {
      name: "without a position it reaches nowhere and reserves nothing",
      act: () => {
        Settings.data.bar.barType = "simple";
        Settings.setScreenOverride("first", "position", "none");
      },
      until: () => !BarService.reservesSpace("first") && BarService.barDepth("first") === 0,
      detail: () => [BarService.reservesSpace("first"), BarService.barDepth("first")]
    },
    {
      name: "and with one again it does",
      act: () => Settings.setScreenOverride("first", "position", "top"),
      until: () => BarService.reservesSpace("first") && BarService.barDepth("first") > 0,
      detail: () => [BarService.reservesSpace("first"), BarService.barDepth("first")]
    },
    {
      name: "toggling them twice hides and shows them",
      act: () => toggleTwice("[false,false]", "[true,true]"),
      until: () => out() === "[true,true]",
      detail: out
    },
    {
      name: "bars hidden before auto-hide was turned on can reveal on hover again",
      act: () => {
        BarService.toggleVisibility();
        if (BarService.anyBarTurnedOn)
          throw new Error("the bars were not turned off");
        setMode("first", "auto_hide");
      },
      until: () => modes() === "auto_hide,always_visible" && out() === "[false,false]" && BarService.isBarAllowed("first"),
      detail: () => [modes(), out()]
    },
    {
      name: "on every output",
      act: () => setMode("second", "auto_hide"),
      until: () => modes() === "auto_hide,auto_hide" && out() === "[false,false]" && BarService.isBarAllowed("second"),
      detail: () => [modes(), out()]
    },
    {
      name: "and toggle brings them back, then hides them",
      act: () => toggleTwice("[true,true]", "[false,false]"),
      until: () => out() === "[false,false]" && BarService.isVisible,
      detail: out
    },
    {
      name: "a frame on an output without a bar follows the commands",
      act: () => {
        const output = Quickshell.screens[0].name;
        Settings.data.bar.barType = "framed";
        BarService.hide();
        if (BarService.isBarAllowed(output))
          throw new Error("hide left the frame");
        BarService.toggleVisibility();
        if (!BarService.isBarAllowed(output))
          throw new Error("toggle did not bring the frame back");
        Settings.data.bar.barType = "simple";
      },
      until: () => BarService.isVisible && Settings.data.bar.barType === "simple",
      detail: () => BarService.isVisible
    },
    {
      name: "a replacement on the same output starts fresh",
      act: () => {
        BarService.show();
        BarService.setBarHovered(firstToken, true);
        BarService.setBarReady(firstToken);
        replacementToken = BarService.registerBarContentWindow(replacement);
      },
      until: () => {
        const state = BarService.barState(replacementToken);
        return state.hidden && !state.hovered && !state.ready && BarService.barState(firstToken) === null && BarService.barPlacementFor("first").edge === "left";
      },
      detail: () => BarService.barState(replacementToken)
    },
    {
      name: "the old window can no longer change or retire it",
      act: () => {
        hoverEvents = [];
        BarService.setBarHidden(firstToken, false);
        BarService.setBarHovered(firstToken, true);
        BarService.setBarReady(firstToken);
        BarService.revealBriefly(firstToken);
        BarService.unregisterBarContentWindow(firstToken);
      },
      until: () => {
        const state = BarService.barState(replacementToken);
        return state?.hidden && !state.hovered && !BarService.isBarReady("first") && hoverEvents.length === 0;
      },
      detail: () => [BarService.barState(replacementToken), hoverEvents]
    },
    {
      name: "readiness ends with the window that reported it",
      act: () => {
        BarService.setBarReady(replacementToken);
        if (!BarService.isBarReady("first"))
          throw new Error("never became ready");
        BarService.unregisterBarContentWindow(replacementToken);
      },
      until: () => !BarService.isBarReady("first") && BarService.barTokenForScreen("first") === 0
    },
    {
      name: "with no auto-hide bar left, hide turns the bar off",
      act: () => {
        BarService.unregisterBarContentWindow(secondToken);
        BarService.hide();
      },
      until: () => !BarService.isVisible
    },
    {
      name: "position none configures no bar",
      act: () => Settings.setScreenOverride("second", "position", "none"),
      until: () => BarService.isBarConfigured("first") && !BarService.isBarConfigured("second") && !BarService.isBarConfigured("")
    },
    {
      name: "an output can be called global and have widgets of its own",
      act: () => {
        Settings.data.bar.widgets.left = [
              {
                id: "Clock"
              }
            ];
        Settings.setScreenOverride("global", "widgets", {
                                     left: [
                                       {
                                         id: "Clock"
                                       }
                                     ],
                                     center: [],
                                     right: []
                                   });
      },
      until: () => Settings.hasScreenOverride("global", "widgets")
    },
    {
      name: "its widget settings are its own",
      act: () => BarService.updateWidgetSettings("global", "left", 0, {
                                                   tag: "own"
                                                 }),
      until: () => Settings.getBarWidgetsForScreen("global").left[0].tag === "own" && Settings.data.bar.widgets.left[0].tag === undefined,
      detail: () => [Settings.getBarWidgetsForScreen("global").left[0].tag, Settings.data.bar.widgets.left[0].tag]
    },
    {
      name: "and plugins find them there",
      until: () => {
        const at = output => PluginInstances.address({
                                                       kind: "bar",
                                                       list: PluginInstances.barList(output),
                                                       section: "left",
                                                       index: 0
                                                     })?.path.join(".");
        return at("global") === "bar.screenOverrides" && at("other") === "bar.widgets.left";
      }
    }
    ]);
  }
}
