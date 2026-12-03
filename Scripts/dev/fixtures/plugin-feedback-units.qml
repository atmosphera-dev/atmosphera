import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Modules.Toast
import qs.Modules.Tooltip
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  property int failed: 0
  property var events: []
  property var offeredToast: null

  function same(name, actual, expected): void {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    if (!passed)
      failed++;
    console.log("FEEDBACK_UNIT|" + JSON.stringify({
                                                    name: name,
                                                    passed: passed,
                                                    actual: actual,
                                                    expected: expected
                                                  }));
  }

  QtObject {
    id: requesterApi
    property bool live: true
    function _feedbackCurrent(): bool {
      return live;
    }
    function updateTooltip(item, content): bool {
      return host.updateTooltip(item, content);
    }
  }

  PanelWindow {
    anchors.top: true
    anchors.left: true
    implicitWidth: 400
    implicitHeight: 200
    screen: Quickshell.screens[0] ?? null
    visible: true

    Item {
      id: hostView
      anchors.fill: parent

      NCircleStat {
        id: cpu
        tooltipApi: requesterApi
        tooltipText: "CPU: 13%"
      }
      NCircleStat {
        id: memory
        tooltipApi: requesterApi
        tooltipText: "Memory: 17%"
      }
      Item {
        id: recycled
        property int presentationIdentity: 0
      }
      Item {
        readonly property var _pluginViewFeedback: host
        Item {
          id: outerItem
        }
        Item {
          id: innerItem
          readonly property var _pluginViewFeedback: QtObject {
            function accepts(api, item): bool {
              return false;
            }
          }
        }
      }
      TooltipContent {
        id: grid
        maxWidth: 2000
      }
      TooltipContent {
        id: leftColumn
        maxWidth: 2000
      }
      TooltipContent {
        id: rightColumn
        maxWidth: 2000
      }
      NText {
        id: rowReference
        visible: false
        text: "Ag"
        pointSize: Style.fontSizeS
        family: grid.family
      }
    }
  }

  PluginViewFeedback {
    id: host
    view: hostView
    api: requesterApi
    screen: Quickshell.screens[0] ?? null
    side: "bottom"
  }

  ToastScreen {
    id: toastScreen
    screen: host.screen
    notificationsOutput: false
    isShowingToast: true
  }

  Connections {
    target: host.tip
    function onVisibleChanged() {
      if (host.tip?.visible)
        Qt.callLater(root.finishGaugeCases);
    }
  }

  Connections {
    target: ToastService.host
    function onRequested(toast) {
      root.offeredToast = toast;
    }
    function onConsumed(toast) {
      root.events.push("consumed");
    }
  }

  function gridCases(): void {
    leftColumn.rows = [["Long on left"]];
    rightColumn.rows = [["Long on right"]];
    grid.rows = [["Long on left", "x"], ["x", "Long on right"]];
    same("sum of maxima from different rows and column spacing", grid.gridWidth, leftColumn.gridWidth + rightColumn.gridWidth + Style.marginM);
    const padded = 2 * grid.extraPadding;
    same("two rows contribute two heights", grid.implicitHeight, Math.ceil(2 * rowReference.implicitHeight + padded));
    const width = grid.implicitWidth;
    const height = grid.implicitHeight;
    grid.rows = [["Much longer on the left than before", "x"], ["x", "Long on right"]];
    same("replacement widens the same two rows", [grid.implicitWidth > width, grid.implicitHeight], [true, height]);
    grid.rows = [];
    same("empty clears grid", [grid.isGridMode, grid.gridWidth, grid.columnCount], [false, 0, 0]);
    grid.rows = [["Ag"]];
    grid.rows = null;
    same("text mode clears prior grid", [grid.isGridMode, grid.gridWidth, grid.extraPadding], [false, 0, grid.padding]);
  }

  function leaseCases(): void {
    same("active API and visible view", host.isCurrent(), true);
    host.available = false;
    same("unavailable host", host.current, false);
    host.available = true;
    requesterApi.live = false;
    same("retired API", host.current, false);
    requesterApi.live = true;
    same("API recovers", host.current, true);
    same("nearest host admits its own requester", ViewLayout.feedbackFor(requesterApi, outerItem) === host, true);
    same("nearest refusal does not fall through", ViewLayout.feedbackFor(requesterApi, innerItem), null);
    same("no capability has no discovered host", ViewLayout.feedbackFor(null, outerItem), null);
    same("valid side and zero delay", [host.tooltipSide({
                                                          side: "left"
                                                        }), host.tooltipDelay({
                                                                                delayMs: 0
                                                                              })], ["left", 0]);
    same("invalid options use host defaults", [host.tooltipSide({
                                                                  side: "invalid"
                                                                }), host.tooltipDelay({
                                                                                        delayMs: -1
                                                                                      })], ["bottom", Style.tooltipDelay]);
    same("open delayed lease on recyclable anchor", host.showTooltip(cpu, "pending", {
                                                                       anchor: recycled,
                                                                       delayMs: 60000
                                                                     }), true);
    same("pending lease is current but not shown", [host.isTipCurrent(), host.tip?.visible], [true, false]);
    recycled.presentationIdentity++;
    same("recycling retires a pending lease", [host.tipCurrent, host.tip], [false, null]);
    same("disabled setting refuses leases", disableAndTry(), false);
    Settings.data.ui.tooltipsEnabled = true;
  }

  function disableAndTry(): bool {
    Settings.data.ui.tooltipsEnabled = false;
    return host.showTooltip(cpu, "disabled", {});
  }

  function toastCases(): void {
    same("unsupported toast kind refused", host.showToast(cpu, {
                                                            kind: "other",
                                                            title: "Test"
                                                          }), false);
    same("toast admitted", host.showToast(cpu, {
                                            kind: "warning",
                                            title: "Test",
                                            action: {
                                              label: "Run",
                                              onTriggered: () => events.push("run")
                                            }
                                          }), true);
    const first = offeredToast;
    same("host dispatcher normalizes receipt", [first.duration, first.actionLabel, first.current()], [4000, "Run", true]);
    first.actionCallback();
    first.actionCallback();
    same("consume once before action", events, ["consumed", "run"]);
    host.showToast(cpu, {
                     kind: "notice",
                     title: "Retired",
                     action: {
                       onTriggered: () => events.push("stale")
                     }
                   });
    const retired = offeredToast;
    host.generation = 1;
    same("generation change invalidates queued toast", retired.current(), false);
    retired.actionCallback();
    same("retired action only consumes", events, ["consumed", "run", "consumed"]);
  }

  function toastScreenCases(): void {
    const directed = {
      output: toastScreen.screen
    };
    const broadcast = {
      output: null
    };
    const other = {
      output: {}
    };
    same("non-preferred output only takes explicitly targeted toasts", [toastScreen.acceptsHostToast(directed), toastScreen.acceptsHostToast(broadcast), toastScreen.acceptsHostToast(other)], [true, false, false]);
    toastScreen.notificationsOutput = true;
    same("preferred output accepts broadcast but not another output", [toastScreen.acceptsHostToast(broadcast), toastScreen.acceptsHostToast(other)], [true, false]);
    toastScreen.messageQueue = [broadcast, other, directed];
    toastScreen.notificationsOutput = false;
    same("losing preference preserves only directed toasts", [toastScreen.messageQueue.length, toastScreen.messageQueue[0] === directed], [1, true]);
    toastScreen.removeConsumedToast(directed);
    same("consumed directed toast removed from queue", toastScreen.messageQueue, []);
    toastScreen.messageQueue = [
          {
            current: () => false
          },
          directed];
    same("dequeue skips retired receipts but preserves legacy toast", toastScreen.takeCurrentToast() === directed, true);
  }

  function finishGaugeCases(): void {
    same("own gauge rendered", host.tip.text, "CPU: 13%");
    cpu.tooltipText = "CPU: 21%";
    same("own gauge updates rendered lease", host.tip.text, "CPU: 21%");
    memory.tooltipText = "Memory: 77%";
    same("other gauge cannot update lease", host.tip.text, "CPU: 21%");
    host.tip.hideImmediately();
    same("hidden popup retires its lease", host.tip, null);
    console.log("FEEDBACK_UNITS_DONE|" + failed);
    Qt.quit();
  }

  Component.onCompleted: Qt.callLater(() => {
    Settings.data.ui.tooltipsEnabled = true;
    gridCases();
    leaseCases();
    toastCases();
    toastScreenCases();
    same("own gauge got a lease", host.showTooltip(cpu, cpu.tooltipText, {
                                                     delayMs: 0
                                                   }), true);
  })
}
