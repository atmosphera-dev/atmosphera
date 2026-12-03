pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "PluginViewLayout.js" as ViewLayout
import qs.Services.UI

// One native API owns only its live detached tooltip leases. Toasts don't
// allocate a lease and may outlive the originating window.
QtObject {
  id: root

  required property QtObject owner
  required property QtObject revision
  required property string pluginId
  required property var ownerCurrent
  property list<PluginViewFeedback> _leases: []

  onRevisionChanged: clearLeases()

  property Connections _retirement: Connections {
    target: root._leases.length ? Service : null
    function onPluginPresentationInvalidated(pluginId) {
      root.invalidatePlugin(pluginId);
    }
  }

  property Component _leaseFactory: Component {
    PluginViewFeedback {
      id: lease
      required property QsWindow window
      available: root.windowCurrent(lease.window, lease.view, lease.screen)
      bounds: root.windowBounds(lease.view, lease.screen)
      onTipRetired: Qt.callLater(root.releaseIdleLeases)
    }
  }

  function windowCurrent(window: QsWindow, view: Item, output: ShellScreen): bool {
    return !!window?.visible && window.backingWindowVisible && !!view?.visible && window.contentItem === view && window.screen === output && !!output && Quickshell.screens.includes(output);
  }

  function windowBounds(view: Item, output: ShellScreen): rect {
    if (!view || !output)
      return Qt.rect(0, 0, 0, 0);
    const origin = view.mapToGlobal(0, 0);
    return Qt.rect(origin.x - output.x, origin.y - output.y, view.width, view.height);
  }

  function originFor(item: Item): var {
    if (!item || !owner || !ownerCurrent())
      return null;
    const window = item.QsWindow.window as QsWindow;
    const view = item.QsWindow.contentItem;
    const output = window?.screen ?? null;
    if (!windowCurrent(window, view, output) || !ViewLayout.containsVisibleItem(view, item))
      return null;
    return {
      window,
      view,
      output
    };
  }

  function shellRequestCurrent(output: ShellScreen): var {
    const host = root;
    const api = owner;
    const admittedRevision = revision;
    return () => !!host && host.toastCurrent(api, admittedRevision, output);
  }

  function requestShellPanel(item: Item, destination: string, request): bool {
    const origin = originFor(item);
    return !!origin && (request.anchor === undefined || (request.anchor instanceof Item && ViewLayout.containsVisibleItem(origin.view, request.anchor))) && PanelService.requestShellPanel(origin.output, destination, request.action, null);
  }

  function isShellPanelOpen(item: Item, destination: string): bool {
    const origin = originFor(item);
    return !!origin && PanelService.isShellPanelOpen(origin.output, destination);
  }

  function requestLauncher(item: Item, request, onClosed): bool {
    const origin = originFor(item);
    return !!origin && PanelService.requestLauncher(origin.output, request, onClosed, shellRequestCurrent(origin.output));
  }

  function prepareCapture(item: Item, callback): bool {
    const origin = originFor(item);
    return !!origin && PanelService.prepareCapture(origin.output, callback, shellRequestCurrent(origin.output));
  }

  function toastCurrent(api, admittedRevision, output): bool {
    return !!api && owner === api && !!admittedRevision && revision === admittedRevision && ownerCurrent() && !!output && Quickshell.screens.includes(output);
  }

  function submitToast(request, api, admittedRevision, output): bool {
    // This closure is independent of the requester and window in originFor().
    function current() {
      return !!root && root.toastCurrent(api, admittedRevision, output);
    }
    return ToastService.host.show(request, current, output);
  }

  function showToast(item, request): bool {
    const origin = originFor(item);
    return !!origin && submitToast(request, owner, revision, origin.output);
  }

  function leaseFor(origin): var {
    if (!origin)
      return null;
    for (const lease of _leases) {
      if (lease.window === origin.window && lease.current)
        return lease;
    }
    return null;
  }

  function releaseLease(lease): void {
    if (!lease || !_leases.includes(lease))
      return;
    _leases = _leases.filter(candidate => candidate !== lease);
    lease.retireTip();
    lease.destroy();
  }

  function releaseIdleLease(lease): void {
    // Same-stack shows can replace a tip without replacing its lease.
    if (lease && !lease.hasTip)
      releaseLease(lease);
  }

  function releaseIdleLeases(): void {
    // Qt.callLater coalesces calls for a function; check every live lease.
    for (const lease of Array.from(_leases))
      releaseIdleLease(lease);
  }

  function clearLeases(): void {
    for (const lease of Array.from(_leases))
      releaseLease(lease);
  }

  function invalidatePlugin(pluginId): void {
    if (root.revision && pluginId === root.pluginId)
      clearLeases();
  }

  function showTooltip(item, content, options): bool {
    const origin = originFor(item);
    const anchor = options?.anchor ?? item;
    if (!origin || !(anchor instanceof Item) || !ViewLayout.containsVisibleItem(origin.view, anchor))
      return false;
    let lease = leaseFor(origin);
    if (!lease) {
      lease = _leaseFactory.createObject(root, {
                                           api: owner,
                                           window: origin.window,
                                           view: origin.view,
                                           screen: origin.output
                                         });
      if (!lease)
        return false;
      _leases = [..._leases, lease];
    }
    const shown = lease.showTooltip(item, content, options);
    if (!shown)
      releaseIdleLease(lease);
    return shown;
  }

  function updateTooltip(item, content, anchor): bool {
    return leaseFor(originFor(item))?.updateTooltip(item, content, anchor) ?? false;
  }

  function hideTooltip(item, anchor, options): bool {
    return leaseFor(originFor(item))?.hideTooltip(item, anchor, options) ?? false;
  }
}
