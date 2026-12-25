import QtQuick
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Compositor
import qs.Services.UI

// Which bar a workspace switch reveals. The first output's bar auto-hides and the
// second one's doesn't, whatever the global display mode in the profile says.
Item {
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
    screen: QtObject {
      readonly property string name: "first"
    }
  }

  property int firstToken: 0
  property int secondToken: 0
  property int replacementToken: 0
  property int switches: 0
  property var hoverEvents: []

  Connections {
    target: BarService
    function onBarHoverStateChanged(token, hovered) {
      root.hoverEvents = root.hoverEvents.concat([[token, hovered]]);
    }
  }

  function modes(): string {
    return [firstToken, secondToken].map(token => BarService.barState(token)?.mode ?? "").join(",");
  }

  function hidden(token: int): bool {
    return BarService.barState(token)?.hidden ?? false;
  }

  // What the compositor publishes when a new workspace gets the focus on this output
  function switchTo(output: string): void {
    CompositorService.workspaces.clear();
    CompositorService.workspaces.append({
                                          id: "workspace-" + (++switches),
                                          idx: switches,
                                          name: "",
                                          output: output,
                                          isFocused: true,
                                          isActive: true,
                                          isUrgent: false,
                                          isOccupied: true
                                        });
    CompositorService.workspaceChanged();
  }

  function hideFirst(): void {
    BarService.setBarHidden(firstToken, true);
    hoverEvents = [];
  }

  // The reveal waits for a short while. It is settled once nothing waits.
  function settled(): bool {
    return BarService._pendingWorkspaceBar === 0;
  }

  function requireWaiting(): void {
    if (settled())
      throw new Error("no reveal was waiting");
  }

  function observed(): var {
    return [modes(), hidden(firstToken), hidden(replacementToken), BarService._pendingWorkspaceBar, hoverEvents];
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
                    // Its own switch would replace one of the fixture's.
                    name: "the session's own workspace has been announced",
                    until: () => !!CompositorService.getCurrentWorkspace()?.output,
                    detail: () => CompositorService.workspaces.count
                  },
                  {
                    name: "only the first output's bar auto-hides",
                    act: () => {
                      firstToken = BarService.registerBarContentWindow(first);
                      secondToken = BarService.registerBarContentWindow(second);
                    },
                    until: () => modes() === "auto_hide,always_visible" && hidden(firstToken) && !hidden(secondToken),
                    detail: observed
                  },
                  {
                    name: "a workspace switch on its output reveals it",
                    act: () => switchTo("first"),
                    until: () => settled() && !hidden(firstToken) && JSON.stringify(hoverEvents) === JSON.stringify([[firstToken, false]]),
                    detail: observed
                  },
                  {
                    name: "the option turned off before the reveal keeps it hidden",
                    act: () => {
                      hideFirst();
                      switchTo("first");
                      requireWaiting();
                      Settings.data.bar.showOnWorkspaceSwitch = false;
                    },
                    until: () => settled() && hidden(firstToken) && hoverEvents.length === 0,
                    detail: observed
                  },
                  {
                    name: "a switch to the other output takes back the reveal and touches neither bar",
                    act: () => {
                      Settings.data.bar.showOnWorkspaceSwitch = true;
                      hideFirst();
                      switchTo("first");
                      requireWaiting();
                      switchTo("second");
                    },
                    until: () => settled() && hidden(firstToken) && hoverEvents.length === 0,
                    detail: observed
                  },
                  {
                    name: "a bar window that is replaced before the reveal passes nothing on",
                    act: () => {
                      hideFirst();
                      switchTo("first");
                      requireWaiting();
                      replacementToken = BarService.registerBarContentWindow(replacement);
                    },
                    until: () => settled() && hidden(replacementToken) && hoverEvents.length === 0,
                    detail: observed
                  },
                  {
                    name: "the decision follows each bar's own mode and the option",
                    until: () => {
                      const on = [replacementToken, secondToken, firstToken, 0].map(token => BarService.revealsOnWorkspaceSwitch(token));
                      Settings.data.bar.showOnWorkspaceSwitch = false;
                      const off = BarService.revealsOnWorkspaceSwitch(replacementToken);
                      Settings.data.bar.showOnWorkspaceSwitch = true;
                      return JSON.stringify([on, off]) === "[[true,false,false,false],false]";
                    }
                  }
                ]);
  }
}
