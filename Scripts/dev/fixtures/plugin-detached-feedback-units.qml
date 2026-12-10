import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import "../../../Services/UI/LauncherToastReceipt.js" as ToastReceipt
import qs.Commons
import qs.Modules.Panels.Launcher
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  property int failed: 0
  property bool started: false
  property var submitted: []
  readonly property string key: "m4b-unit"
  readonly property string providerKey: "plugin:" + key
  readonly property ShellScreen output: Quickshell.screens[0] ?? null
  readonly property var request: ({
                                    kind: "notice",
                                    title: "Detached unit"
                                  })

  QtObject {
    id: api
    readonly property string pluginId: root.key
    property bool active: true
    function _feedbackCurrent(): bool {
      return active;
    }
  }
  QtObject {
    id: replacement
    readonly property string pluginId: root.key
  }
  PluginDetachedFeedback {
    id: route
    owner: api
    revision: api
    pluginId: api.pluginId
    ownerCurrent: api._feedbackCurrent
  }
  FloatingWindow {
    id: first
    screen: root.output
    Item {
      id: requester
      anchors.fill: parent
      Rectangle {
        id: anchor
        width: 10
        height: 10
      }
      Item {
        id: refused
        readonly property QtObject _pluginPresentation: QtObject {}
      }
      Item {
        id: mounted
        readonly property PluginViewFeedback _pluginViewFeedback: PluginViewFeedback {
          view: mounted
          api: route.owner
          screen: root.output
        }
      }
    }
  }
  FloatingWindow {
    id: second
    screen: root.output
    Item {
      id: foreign
      anchors.fill: parent
    }
  }
  Window {
    visible: true
    Item {
      id: plain
      anchors.fill: parent
    }
  }
  LauncherCore {
    id: launcher
    visible: false
    screen: root.output
  }
  Connections {
    target: ToastService.host
    function onRequested(entry) {
      root.submitted.push(entry);
    }
  }

  function lastSubmission() {
    return submitted[submitted.length - 1];
  }

  function same(name, actual, expected): void {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    if (!passed)
      failed++;
    console.log("M4B_UNIT|" + JSON.stringify({
                                               name,
                                               passed,
                                               actual,
                                               expected
                                             }));
  }

  function receipts(): void {
    const screen = {
      name: "A"
    };
    let activeScreen = screen;
    let time = 0;
    let warnings = 0;
    let calls = 0;
    let receipt;
    let delivery;
    let dispatchedOutput;
    let recursive;
    function current() {
      return activeScreen === screen;
    }
    function clock() {
      return time;
    }
    function warn() {
      warnings++;
    }
    function dispatch(options, guard, output) {
      calls++;
      delivery = guard;
      dispatchedOutput = output;
      recursive = receipt.show(options);
      return options.valid;
    }
    function issue() {
      return ToastReceipt.issue(screen, current, dispatch, clock, warn);
    }
    same("issue refuses no output", ToastReceipt.issue(null, current, dispatch, clock, warn), null);
    receipt = issue();
    const at = issue();
    const after = issue();
    same("issues only frozen show capability", [Object.isFrozen(receipt), Object.keys(receipt)], [true, ["show"]]);
    time = 29999;
    same("just before deadline", receipt.show({
                                                valid: true
                                              }), true);
    same("consume before dispatch and coalesce stale warning", [recursive, receipt.show({
                                                                                          valid: true
                                                                                        }), calls, warnings], [false, false, 1, 1]);
    same("exact output object dispatched", dispatchedOutput === screen, true);
    time++;
    same("at deadline", at.show({
                                  valid: true
                                }), false);
    time++;
    same("after deadline", after.show({
                                        valid: true
                                      }), false);
    same("delivery guard ignores consumption and submission deadline", delivery(), true);
    const stale = issue();
    activeScreen = {
      name: "A"
    };
    same("disappeared output does not retarget same-name replacement", [stale.show({
                                                                                     valid: true
                                                                                   }), delivery(), issue()], [false, false, null]);
    activeScreen = screen;
    receipt = issue();
    same("invalid request also consumes", [receipt.show({
                                                          valid: false
                                                        }), receipt.show({
                                                                           valid: true
                                                                         }), calls], [false, false, 2]);
  }

  function launcherCases(): void {
    LifecycleFixtures.PluginLifecycleFixture.publish(key, {
                                                       api
                                                     });
    LauncherProviderRegistry.providerInstances = {
      [providerKey]: first
    };
    launcher.pluginProviderInstances = {
      [providerKey]: first
    };
    launcher.isOpen = true;
    same("ordinary non-plugin result has no capability", launcher.resultHost(second), undefined);
    same("registry refuses built-in id", LauncherProviderRegistry.toastReceiptAdmission("calculator", first, output), null);
    same("registry validates exact provider, revision and output", [LauncherProviderRegistry.isToastOriginCurrent(providerKey, first, api, output), LauncherProviderRegistry.isToastOriginCurrent(providerKey, second, api, output), LauncherProviderRegistry.isToastOriginCurrent(providerKey, first, replacement, output), LauncherProviderRegistry.isToastOriginCurrent(
                                                                      providerKey, first, api, null)], [true, false, false, false]);
    const host = launcher.resultHost(first);
    const receipt = host.deferToast();
    same("same receipt for one invocation, different receipt for another", [!!receipt, host.deferToast() === receipt, launcher.resultHost(first).deferToast() !== receipt], [true, true, true]);
    launcher.isOpen = false;
    same("launcher closes acquisition independently of delivery", host.deferToast(), null);
    same("registry dispatch keeps exact output after close", [receipt?.show(request), lastSubmission()?.output === output, lastSubmission()?.current()], [true, true, true]);
    const pending = LauncherProviderRegistry.toastReceiptAdmission(providerKey, first, output);
    const unused = pending();
    LauncherProviderRegistry.providerInstances = {
      [providerKey]: second
    };
    same("same-key replacement revokes acquisition, receipt and delivery", [pending(), unused?.show(request), lastSubmission()?.current()], [null, false, false]);
    LauncherProviderRegistry.providerInstances = {
      [providerKey]: second
    };
    const revisionCheck = LauncherProviderRegistry.toastReceiptAdmission(providerKey, second, output);
    const revisionReceipt = revisionCheck();
    LifecycleFixtures.PluginLifecycleFixture.publish(key, {
                                                       api: replacement
                                                     });
    same("same provider QObject with replaced plugin revision is stale", [revisionCheck(), revisionReceipt?.show(request)], [null, false]);
    LifecycleFixtures.PluginLifecycleFixture.remove(key);
  }

  function detachedCases(): void {
    const origin = route.originFor(requester);
    const otherOrigin = route.originFor(foreign);
    same("window and content are resolved from the item", [origin?.window === first, origin?.view === first.contentItem, origin?.output === output], [true, true, true]);
    same("plain Qt window is not a Quickshell origin", route.originFor(plain), null);
    same("window validation rejects absent or mismatched root / screen", [route.windowCurrent(first, first.contentItem, output), route.windowCurrent(first, second.contentItem, output), route.windowCurrent(first, first.contentItem, null)], [true, false, false]);
    same("bounds use content geometry", [route.windowBounds(first.contentItem, output).width, route.windowBounds(null, output).width], [first.contentItem.width, 0]);
    same("visible containment is visual, not QObject ancestry", [ViewLayout.containsVisibleItem(first.contentItem, anchor), ViewLayout.containsVisibleItem(first.contentItem, foreign)], [true, false]);
    same("nearest mount wins", ViewLayout.feedbackFor(api, mounted, route) === mounted._pluginViewFeedback, true);
    same("nearest marker without an accepting adapter refuses", ViewLayout.feedbackFor(api, refused, route), null);
    same("missing marker requires explicitly supplied native route", [ViewLayout.feedbackFor(api, requester), ViewLayout.feedbackFor(api, requester, route) === route], [null, true]);
    same("update and hide never allocate", [route.updateTooltip(requester, "none", null), route.hideTooltip(requester, null, null), route.leaseFor(origin), route._leases.length], [false, false, null, 0]);
    same("foreign anchor refuses without allocating", [route.showTooltip(requester, "foreign", {
                                                                           anchor: foreign
                                                                         }), route._leases.length], [false, 0]);
    same("toast submits without a tooltip lease", [route.showToast(requester, request), lastSubmission()?.output === output, route._leases.length], [true, true, 0]);
    const entry = lastSubmission();
    same("toast guard refuses missing output or wrong API", [route.toastCurrent(api, api, null), route.toastCurrent(replacement, api, output)], [false, false]);
    same("invalid toast validation propagates", route.submitToast({}, api, api, output), false);
    Settings.data.ui.tooltipsEnabled = true;
    same("show leases separately per window", [route.showTooltip(requester, "first", {
                                                                   anchor,
                                                                   delayMs: 10000
                                                                 }), route.showTooltip(foreign, "second", {
                                                                                         delayMs: 10000
                                                                                       }), route._leases.length], [true, true, 2]);
    const lease = route.leaseFor(origin);
    const secondLease = route.leaseFor(otherOrigin);
    same("update and hide do not steer a foreign lease", [!!lease?.hasTip, !!secondLease?.hasTip, route.updateTooltip(requester, "foreign", foreign), route.hideTooltip(requester, foreign, null), route.updateTooltip(requester, "local", anchor)], [true, true, false, false, true]);
    route.releaseIdleLease(lease);
    same("idle cleanup never removes a live tip", route.leaseFor(origin) === lease, true);
    same("hide retires the pending tip but not the other window", [route.hideTooltip(requester, anchor, null), lease.hasTip, secondLease.hasTip], [true, false, true]);
    route.releaseIdleLeases();
    same("idle lease is released", route._leases.length, 1);
    same("reparent check starts with a pending tip", route.showTooltip(requester, "moving anchor", {
                                                                         anchor,
                                                                         delayMs: 10000
                                                                       }), true);
    const movingLease = route.leaseFor(origin);
    same("origin checks a live requester, anchor and matching identity", [movingLease.isTipOriginCurrent(requester, anchor, null), movingLease.isTipOriginCurrent(requester, anchor, {})], [true, false]);
    anchor.parent = foreign;
    same("origin rejects reparented anchor", movingLease.isTipOriginCurrent(requester, anchor, null), false);
    same("reparenting out cancels pending tooltip", [movingLease.hasTip, route.updateTooltip(requester, "stale", anchor)], [false, false]);
    route.releaseIdleLease(movingLease);
    anchor.parent = requester;
    same("window hide check starts with a pending tip", route.showTooltip(requester, "closing", {
                                                                            delayMs: 10000
                                                                          }), true);
    const closingLease = route.leaseFor(origin);
    first.visible = false;
    same("closed window refuses new requests but keeps submitted toast live", [route.showToast(requester, request), route.originFor(requester), entry?.current()], [false, null, true]);
    same("window hide eagerly retires a pending tooltip", closingLease.hasTip, false);
    route.releaseIdleLease(closingLease);
    Service.pluginPresentationInvalidated("different");
    same("unrelated retirement does not discard a lease", secondLease.hasTip, true);
    Service.pluginPresentationInvalidated(key);
    same("matching retirement retires and removes the lease synchronously", [secondLease.hasTip, route._leases.length], [false, 0]);
    route.releaseLease(secondLease);
    route.clearLeases();
    api.active = false;
    same("retired API cannot submit and invalidates previously queued entries", [route.originFor(foreign), entry?.current()], [null, false]);
    same("null origin has no lease", route.leaseFor(null), null);
  }

  Timer {
    running: !root.started
    interval: 20
    repeat: true
    onTriggered: root.runWhenReady()
  }

  function runWhenReady(): void {
    if (!output || !first.backingWindowVisible || !second.backingWindowVisible)
      return;
    started = true;
    receipts();
    launcherCases();
    detachedCases();
    console.log("M4B_UNITS_DONE|" + failed);
    Qt.callLater(Qt.quit);
  }
}
