import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Plugins
import qs.Services.UI

// Showing the same target again while its tooltip is leaving keeps the tooltip,
// through the shared service and through a plugin view's own feedback.
ShellRoot {
  id: root

  property var kept: null

  SettingsBootstrap {}

  Loader {
    id: shell
    active: Settings.isLoaded
    onLoaded: root.begin()
    sourceComponent: PanelWindow {
      property alias target: targetItem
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

  // The two routes differ only in how a tooltip is shown, hidden and found.
  function routeSteps(label: string, route: var): var {
    const detail = () => ({
      same: route.tip() === kept,
      visible: route.tip()?.visible ?? null,
      leaving: route.tip()?.animatingOut ?? null,
      text: route.tip()?.text ?? null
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
              return staysWith("one")();
            }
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
            name: "a content update does not bring back a leaving tooltip",
            act: () => {
              kept.hideDelay = 0;
              route.hide();
              route.update("four");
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
    steps.start(routeSteps("service", {
                             tip: () => TooltipService.activeTooltip,
                             show: text => TooltipService.show(target, text, "bottom", 50),
                             hide: () => TooltipService.hide(target),
                             update: text => TooltipService.updateContent(text)
                           }).concat(routeSteps("plugin view", {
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
