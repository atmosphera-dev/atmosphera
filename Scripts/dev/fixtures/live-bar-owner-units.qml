import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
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

  Connections {
    target: BarService
    function onBarHoverStateChanged(token, hovered) {
      root.hoverEvents = root.hoverEvents.concat([[token, hovered]]);
    }
  }

  function hidden(): string {
    return JSON.stringify([firstToken, secondToken].map(token => BarService.barState(token)?.hidden ?? null));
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
                    name: "mixed modes: hide leaves the always-visible bar alone",
                    act: () => {
                      BarService.show();
                      BarService.hide();
                    },
                    until: () => hidden() === "[true,false]" && BarService.isVisible,
                    detail: hidden
                  },
                  {
                    name: "entering auto-hide hides a shown bar",
                    act: () => Settings.setScreenOverride("second", "displayMode", "auto_hide"),
                    until: () => hidden() === "[true,true]",
                    detail: hidden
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
                }
                ]);
  }
}
