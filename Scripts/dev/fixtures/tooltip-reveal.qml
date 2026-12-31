import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Plugins
import qs.Services.UI

// Showing the same target again while its tooltip is leaving keeps the tooltip,
// through the shared service and through a plugin view's own feedback.
// A visible tooltip must also pass a real pointer press to the neighbour below.
ShellRoot {
  id: root

  property var kept: null
  property real fadedTo: 1
  property int neighbourPresses: 0
  property bool visibleAtPress: false

  SettingsBootstrap {}

  Loader {
    id: shell
    active: Settings.isLoaded
    onLoaded: root.begin()
    sourceComponent: PanelWindow {
      property alias target: targetItem
      property alias targetHovered: targetHover.containsMouse
      property alias neighbour: neighbourItem
      property alias feedback: viewFeedback
      anchors.top: true
      anchors.left: true
      implicitWidth: 400
      implicitHeight: 200
      screen: Quickshell.screens[0] ?? null

      Item {
        id: view
        anchors.fill: parent
        Rectangle {
          id: targetItem
          width: 100
          height: 40
          MouseArea {
            id: targetHover
            anchors.fill: parent
            hoverEnabled: true
          }
        }
        Rectangle {
          id: neighbourItem
          y: targetItem.height
          width: 400
          height: 160
          MouseArea {
            anchors.fill: parent
            onPressed: {
              root.neighbourPresses++;
              root.visibleAtPress = !!root.kept?.visible;
            }
          }
        }
      }
      QtObject {
        id: viewApi
      }
      PluginViewFeedback {
        id: viewFeedback
        view: view
        api: viewApi
        screen: Quickshell.screens[0] ?? null
        side: "bottom"
        generation: 1
      }
    }
  }

  FixtureSteps {
    id: steps
  }

  Process {
    id: pointer
    command: [Quickshell.env("TOOLTIP_TEST_POINTER")]
    stdinEnabled: true
    property bool ready: false
    property int pending: 0
    function send(lines: var): void {
      pending = lines.length;
      for (const line of lines)
        write(line + "\n");
    }
    stdout: SplitParser {
      onRead: line => {
        if (line === "READY")
          pointer.ready = true;
        else if (line === "OK")
          pointer.pending--;
        else
          throw new Error("unexpected pointer reply: " + line);
      }
    }
  }

  function body(): var {
    const children = kept.contentItem.children;
    for (let i = 0; i < children.length; ++i)
      if ("gridPaddingVertical" in children[i])
        return children[i];
    return null;
  }

  // The two routes differ only in how a tooltip is shown, hidden and found.
  function routeSteps(label: string, route: var): var {
    const detail = () => ({
      same: route.tip() === kept,
      visible: route.tip()?.visible ?? null,
      leaving: route.tip()?.animatingOut ?? null,
      text: route.tip()?.text ?? null,
      neighbourPresses: neighbourPresses,
      visibleAtPress: visibleAtPress,
      pointerPending: pointer.pending
    });
    function staysWith(text) {
      return () => kept && route.tip() === kept && kept.visible && !kept.animatingOut && kept.text === text;
    }
    return [
          {
            name: "appears",
            act: () => route.show("one"),
            until: () => {
              kept = route.tip();
              return staysWith("one")() && body().opacity === 1;
            }
          },
          {
            name: "visible tooltip lets a real pointer press the neighbouring target",
            act: () => {
              neighbourPresses = 0;
              visibleAtPress = false;
              const tip = kept;
              const target = shell.item.target;
              const neighbour = shell.item.neighbour;
              const point = target.mapToGlobal(tip.anchorX + tip.width / 2, tip.anchorY + tip.height / 2);
              const local = neighbour.mapFromGlobal(point.x, point.y);
              if (local.x <= 0 || local.x >= neighbour.width || local.y <= 0 || local.y >= neighbour.height)
                throw new Error("tooltip centre does not overlap its neighbour");
              if (!tip.visible)
                throw new Error("tooltip was not visible before the press");
              const screen = shell.item.screen;
              pointer.send(["move " + Math.round(point.x) + " " + Math.round(point.y) + " " + screen.width + " " + screen.height, "button 272 1", "button 272 0"]);
            },
            until: () => pointer.pending === 0 && neighbourPresses === 1 && visibleAtPress
          },
          {
            name: "returning while it fades out keeps it, with the new text",
            act: () => {
              route.hide();
              if (!kept.animatingOut)
                throw new Error("the tooltip was not leaving");
              route.show("two");
            },
            settle: 20,
            until: staysWith("two")
          },
          {
            name: "returning with the same text keeps it too",
            act: () => {
              route.hide();
              route.show("two");
            },
            settle: 20,
            until: staysWith("two")
          },
          {
            name: "returning during the hide delay keeps it",
            act: () => {
              kept.hideDelay = 300;
              route.hide();
              route.show("three");
            },
            settle: 20,
            until: staysWith("three")
          },
          {
            name: "is part-way through a fade",
            act: () => {
              kept.hideDelay = 0;
              // Long enough for a loaded machine to see it half faded
              kept.animationDuration = 4000;
              route.hide();
            },
            until: () => kept.animatingOut && body().opacity < 0.8 && body().opacity > 0
          },
          {
            name: "returning then continues from where the fade had got to",
            act: () => {
              fadedTo = body().opacity;
              kept.animationDuration = 300;
              route.show("four");
              if (fadedTo <= 0 || fadedTo >= 0.8 || Math.abs(body().opacity - fadedTo) > 0.01)
                throw new Error("faded to " + fadedTo + ", reopened from " + body().opacity);
            },
            settle: 20,
            until: () => staysWith("four")() && body().opacity === 1 && body().scale === 1
          },
          {
            name: "a content update does not bring back a leaving tooltip",
            act: () => {
              kept.hideDelay = 0;
              route.hide();
              route.update("five");
            },
            settle: 20,
            until: () => route.tip() === null
          }
        ].map(step => Object.assign({}, step, {
                                      name: label + ": " + step.name,
                                      detail: detail
                                    }));
  }

  function begin(): void {
    const target = shell.item.target;
    const feedback = shell.item.feedback;
    steps.start([
                  {
                    name: "virtual pointer is ready",
                    act: () => pointer.running = true,
                    until: () => pointer.ready
                  },
                  {
                    name: "real pointer has entered the first target",
                    act: () => {
                      const point = target.mapToGlobal(target.width / 2, target.height / 2);
                      const screen = shell.item.screen;
                      pointer.send(["move " + Math.round(point.x) + " " + Math.round(point.y) + " " + screen.width + " " + screen.height]);
                    },
                    until: () => pointer.pending === 0 && shell.item.targetHovered
                  }
                ].concat(routeSteps("service", {
                                      tip: () => TooltipService.activeTooltip,
                                      show: text => TooltipService.show(target, text, "bottom", 50),
                                      hide: () => TooltipService.hide(target),
                                      update: text => TooltipService.updateContent(text)
                                    }), routeSteps("plugin view", {
                                                     tip: () => feedback.tip,
                                                     show: text => feedback.showTooltip(target, text, {
                                                                                          delayMs: 50
                                                                                        }),
                                                     hide: () => feedback.hideTooltip(target),
                                                     update: text => feedback.updateTooltip(target, text)
                                                   }), [
                           {
                             name: "plugin view: showing again before it appears keeps its delay",
                             act: () => {
                               feedback.showTooltip(target, "early", {
                                                      delayMs: 800
                                                    });
                               kept = feedback.tip;
                               feedback.showTooltip(target, "late", {
                                                      delayMs: 800
                                                    });
                               if (feedback.tip !== kept || kept.visible)
                                 throw new Error("the pending tooltip was replaced or shown early");
                             },
                             until: () => feedback.tip === kept && kept.visible && kept.text === "late"
                           },
                           {
                             name: "a retired tooltip cannot be renewed",
                             act: () => {
                               const old = feedback.tip;
                               feedback.retireTip();
                               if (old.renewReveal("again"))
                                 throw new Error("renewed after retirement");
                             },
                             settle: 5,
                             until: () => feedback.tip === null
                           }
                         ]));
  }
}
