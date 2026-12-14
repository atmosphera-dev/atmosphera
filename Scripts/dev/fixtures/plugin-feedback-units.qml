import QtQuick
import Quickshell
import "../../../Helpers/PresentationIdentity.js" as PresentationIdentity
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Modules.MainScreen
import qs.Modules.Panels.Launcher
import qs.Modules.Panels.Settings.DesktopWidgets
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
  property var desktopReceipt: null
  property int menuDispatches: 0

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

      LauncherCore {
        id: launcher
        visible: false
        screen: host.screen
      }
      NPluginSettingsPopup {
        id: pluginPopup
      }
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
        id: windowTile
        width: 40
        height: 40
        property var modelData: ({
                                   id: 14,
                                   title: "Initial"
                                 })
        property bool useSnapshot: false
        readonly property var presentationIdentity: useSnapshot ? modelData : String(modelData.id)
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

  Window {
    id: desktopWindow
    width: 640
    height: 480
    visible: true

    DesktopWidgetSettingsDialog {
      id: desktopDialog
      parent: desktopWindow.contentItem
      feedback: host
    }
  }

  Connections {
    target: desktopDialog
    function onOpened() {
      root.checkOpenDesktopDialog();
      // Avoid closing reentrantly from the opened signal.
      Qt.callLater(desktopDialog.close);
    }
    function onClosed() {
      root.checkClosedDesktopDialog();
      root.popupReceiptCases();
      root.same("own gauge got a lease", host.showTooltip(cpu, cpu.tooltipText, {
                                                            delayMs: 0
                                                          }), true);
    }
  }

  HostTooltip {
    id: controlRoute
  }

  PluginViewFeedback {
    id: host
    view: hostView
    api: requesterApi
    screen: Quickshell.screens[0] ?? null
    side: "bottom"
    generation: 1
  }

  PluginViewPresentation {
    id: menuHost
    view: hostView
    api: requesterApi
    screen: host.screen
  }

  PopupMenuWindow {
    id: menuWindow
    shellScreen: host.screen
    legacyAvailable: false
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
    reparentCases();
  }

  function reparentCases(): void {
    const parent = outerItem.parent;
    same("show pending lease before requester reparent", host.showTooltip(outerItem, "pending", {
                                                                            anchor: recycled,
                                                                            delayMs: 60000
                                                                          }) && host.tipCurrent, true);
    console.log("FEEDBACK_REPARENT_BEGIN");
    outerItem.parent = hostView.parent;
    same("reparenting a still-visible requester retires its lease", [outerItem.visible, host.tipCurrent, host.tip], [true, false, null]);
    outerItem.parent = parent;
    same("returning to the host does not revive the old lease", [host.tipCurrent, host.tip], [false, null]);
    console.log("FEEDBACK_REPARENT_END");
  }

  function disableAndTry(): bool {
    Settings.data.ui.tooltipsEnabled = false;
    return host.showTooltip(cpu, "disabled", {});
  }

  function openWindowMenu(): bool {
    return menuHost.showMenu(windowTile, [
                               {
                                 id: "pin",
                                 label: "Pin"
                               }
                             ], () => menuDispatches++, {});
  }

  function explicitIdentityCases(): void {
    const valid = ["", "14", 14, true, requesterApi];
    const invalid = [
            {
              id: 14
            },
            {
              objectName: "pretender"
            },
            [], null, undefined, NaN];
    same("explicit identity accepts only scalars and Qt objects", [...valid, ...invalid].map(value => PresentationIdentity.isValidExplicitIdentity(value)), [true, true, true, true, true, false, false, false, false, false, false]);
    same("explicit identity equality is strict and rejects invalid values", [PresentationIdentity.sameExplicitIdentity(requesterApi, requesterApi), PresentationIdentity.sameExplicitIdentity("", ""), PresentationIdentity.sameExplicitIdentity("14", 14), PresentationIdentity.sameExplicitIdentity(invalid[0], invalid[0])], [true, true, false, false]);
  }

  function windowIdentityCases(): void {
    same("show menu on window key", openWindowMenu(), true);
    same("show tooltip on window key", host.showTooltip(windowTile, "Window", {
                                                          delayMs: 60000
                                                        }), true);
    windowTile.modelData = {
      id: 14,
      title: "Refreshed"
    };
    same("same window keeps its menu and tooltip", [menuWindow.ownsPluginMenu(menuHost), host.tipCurrent], [true, true]);
    windowTile.modelData = {
      id: 15,
      title: "Reused"
    };
    same("new window retires the tooltip", [host.tipCurrent, host.tip], [false, null]);
    Qt.callLater(finishWindowIdentityCases);
  }

  function finishWindowIdentityCases(): void {
    same("new window dismisses the menu", [menuWindow.visible, menuWindow.popupContentItem], [false, null]);
    same("reopen menu on the new window", openWindowMenu(), true);
    const staleMenu = menuWindow.popupContentItem as NPopupContextMenu;
    const staleRow = staleMenu?.model[0];
    windowTile.modelData = {
      id: 16,
      title: "Reused again"
    };
    staleMenu?.triggered("", staleRow);
    same("reused window cannot dispatch a stale action", menuDispatches, 0);

    same("open menu and tooltip before invalid identity update", [openWindowMenu(), host.showTooltip(windowTile, "Window", {
                                                                                                       delayMs: 60000
                                                                                                     })], [true, true]);
    windowTile.useSnapshot = true;
    same("snapshot update retires the tooltip", [host.tipCurrent, host.tip], [false, null]);
    windowTile.modelData = {
      id: 16,
      title: "Second snapshot"
    };
    Qt.callLater(rejectSnapshotCases);
  }

  function rejectSnapshotCases(): void {
    same("snapshot update dismisses the menu", [menuWindow.visible, menuWindow.popupContentItem], [false, null]);
    same("plain object cannot anchor either request", [openWindowMenu(), host.showTooltip(windowTile, "Window", {})], [false, false]);
    windowTile.modelData = [];
    same("array cannot anchor either request", [openWindowMenu(), host.showTooltip(windowTile, "Window", {})], [false, false]);
    menuWindow.close();
    host.retireTip();
    desktopDialog.open();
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
    host.generation++;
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

  function routingCases(): void {
    same("explicit bar side wins", BarService.pillTooltipSide({
                                                                tooltipDirection: "left"
                                                              }, requesterApi, host.screen), "left");
    same("host chooses the bar side without a layout", BarService.pillTooltipSide(null, requesterApi, host.screen) === undefined, true);
    same("legacy pill keeps native side", BarService.pillTooltipSide(null, null, host.screen), BarService.getTooltipDirection(host.screen.name));
    controlRoute.api = {};
    controlRoute.show(cpu, "No capability", "bottom", 1200);
    same("host without method does not fall back", !!TooltipService.pendingTooltip, false);
    controlRoute.api = null;
    controlRoute.show(cpu, "Legacy", "bottom", 1200);
    same("unhosted control takes the legacy route", TooltipService.pendingTooltip?.targetItem === cpu, true);
    controlRoute.hide(cpu, cpu);
  }

  function presentationCases(): void {
    const provider = {};
    LauncherProviderRegistry.providerInstances = {
      "plugin:unit": provider
    };
    launcher.pluginProviderInstances = {
      "plugin:unit": provider
    };
    launcher.isOpen = true;
    const capability = launcher.resultHost(provider);
    same("live launcher result can submit a toast", capability.showToast({
                                                                           kind: "notice",
                                                                           title: "Live action"
                                                                         }), true);
    const submitted = offeredToast;
    launcher.isOpen = false;
    same("closed launcher rejects retained capability and queued toast", [capability.showToast({
                                                                                                 kind: "notice",
                                                                                                 title: "Closed"
                                                                                               }), submitted?.current() ?? null], [false, false]);
    launcher.isOpen = true;
    same("reopen does not revive old generation", capability.showToast({
                                                                         kind: "notice",
                                                                         title: "Old action"
                                                                       }), false);
    const fresh = launcher.resultHost(provider);
    LauncherProviderRegistry.providerInstances = {
      "plugin:unit": {}
    };
    same("replacement retires previous provider", fresh.showToast({
                                                                    kind: "notice",
                                                                    title: "Old provider"
                                                                  }), false);
    launcher.isOpen = false;
    LauncherProviderRegistry.providerInstances = {};
  }

  function checkOpenDesktopDialog(): void {
    const generation = desktopDialog.tooltipApi.generation;
    const origin = host.generation;
    desktopReceipt = {
      generation,
      origin
    };
    same("live desktop open failure can be reported", [desktopDialog.visible, generation > 0, desktopDialog.shouldReportOpeningFailure(generation, origin)], [true, true, true]);
    host.generation++;
    same("retired desktop host suppresses open failure", desktopDialog.shouldReportOpeningFailure(generation, origin), false);
    host.generation = origin;
  }

  function checkClosedDesktopDialog(): void {
    same("old desktop dialog cannot report after close", [desktopDialog.visible, desktopDialog.shouldReportOpeningFailure(desktopReceipt.generation, desktopReceipt.origin)], [false, false]);
  }

  function popupReceiptCases(): void {
    const receipt = {
      host: host,
      generation: host.generation
    };
    same("popup receipt tracks invoking generation", pluginPopup.receiptIsCurrent(receipt), true);
    host.generation++;
    same("popup receipt is stale after host advances", pluginPopup.receiptIsCurrent(receipt), false);
  }

  Component.onCompleted: Qt.callLater(() => {
    Settings.data.ui.tooltipsEnabled = true;
    gridCases();
    leaseCases();
    toastCases();
    toastScreenCases();
    routingCases();
    presentationCases();
    explicitIdentityCases();
    windowIdentityCases();
  })
}
