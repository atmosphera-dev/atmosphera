pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "../../Helpers/ObjectsInUse.js" as ObjectsInUse
import "../../Helpers/PresentationIdentity.js" as PresentationIdentity
import "PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Modules.Tooltip
import qs.Services.UI

// Native adapter owned by one visual host, not by a cached pluginApi.
QtObject {
  id: root
  required property Item view
  required property QtObject api
  required property ShellScreen screen
  property bool available: true
  property var generation: null
  property string side: "auto"
  property rect bounds: Qt.rect(0, 0, screen?.width ?? 0, screen?.height ?? 0)
  readonly property bool current: isCurrent()
  property Tooltip tip: null
  readonly property bool hasTip: tip !== null
  signal tipRetired
  property TipOrigin _tipOrigin: null
  readonly property bool tipCurrent: isTipCurrent()
  onViewChanged: retireTip()
  onApiChanged: retireTip()
  onScreenChanged: retireTip()
  onGenerationChanged: retireTip()

  property Component renderer: Component {
    Tooltip {}
  }

  // A tip's observer reads its own origin, never the active-origin pointer.
  // Retirement can clear that pointer synchronously without reentering it.
  component TipOrigin: QtObject {
    id: origin
    required property Item requester
    required property Item anchor
    required property var anchorIdentity
    required property var checkCurrent
    required property var retire
    readonly property bool current: checkCurrent(requester, anchor, anchorIdentity)
    property bool _identityWarned: false

    onCurrentChanged: retire(origin)

    function warnInvalidIdentity(value): void {
      if (_identityWarned || value === null || value === undefined || PresentationIdentity.isValidExplicitIdentity(value))
        return;
      _identityWarned = true;
      Logger.w("TooltipAnchor", "presentationIdentity must be a scalar or live QObject; plain JS snapshots are unsupported");
    }
  }

  property Component _originFactory: Component {
    TipOrigin {
      checkCurrent: root.isTipOriginCurrent
      retire: root.retireStaleTip
    }
  }

  Component.onCompleted: ObjectsInUse.hold(root)
  Component.onDestruction: ObjectsInUse.release(root)

  function identity(item): var {
    return item && "presentationIdentity" in item ? item.presentationIdentity : null;
  }

  function apiCurrent(requesterApi): bool {
    return requesterApi?._feedbackCurrent?.() ?? true;
  }

  function isCurrent(): bool {
    return available && !!screen && !!api && !!view?.visible && apiCurrent(api);
  }

  function isTipCurrent(): bool {
    return _tipOrigin?.current ?? false;
  }

  function isTipOriginCurrent(requester: Item, anchor: Item, anchorIdentity: var): bool {
    return Settings.data.ui.tooltipsEnabled && accepts(api, requester) && contains(anchor) && ("presentationIdentity" in anchor ? PresentationIdentity.sameExplicitIdentity(anchorIdentity, identity(anchor)) : anchorIdentity === null);
  }

  function retireStaleTip(origin: TipOrigin): void {
    if (_tipOrigin === origin && !origin.current) {
      origin.warnInvalidIdentity(identity(origin.anchor));
      retireTip();
    }
  }

  function contains(item): bool {
    return item instanceof Item && ViewLayout.containsVisibleItem(view, item);
  }

  function accepts(requesterApi, item): bool {
    return current && requesterApi === api && contains(item);
  }

  function acceptsToastOrigin(origin, item): bool {
    return view === origin.view && screen === origin.screen && generation === origin.generation && accepts(origin.api, item);
  }

  function showToast(item, request): bool {
    if (!accepts(api, item))
      return false;
    const owner = root;
    const origin = {
      view: view,
      api: api,
      screen: screen,
      generation: generation
    };
    return ToastService.host.show(request, () => !!owner && owner.acceptsToastOrigin(origin, item));
  }

  function validContent(content): bool {
    return (typeof content === "string" && content.length > 0) || (Array.isArray(content) && content.length > 0 && content.every(row => Array.isArray(row)));
  }

  function tooltipSide(options): string {
    return ["auto", "top", "bottom", "left", "right"].includes(options?.side) ? options.side : side;
  }

  function tooltipDelay(options): var {
    return Number.isInteger(options?.delayMs) && options.delayMs >= 0 ? options.delayMs : Style.tooltipDelay;
  }

  function retireHiddenTip(popup): void {
    if (tip === popup && !popup.visible)
      retireTip();
  }

  function showTooltip(item, content, options: var): bool {
    const target = options?.anchor ?? item;
    if (!Settings.data.ui.tooltipsEnabled || !accepts(api, item) || !contains(target) || !validContent(content))
      return false;
    if (tip && tipCurrent && _tipOrigin.requester === item && _tipOrigin.anchor === target && tip.renewReveal(content))
      return true;
    retireTip();
    const anchorIdentity = identity(target);
    const origin = _originFactory.createObject(root, {
                                                 requester: item,
                                                 anchor: target,
                                                 anchorIdentity: anchorIdentity
                                               }) as TipOrigin;
    origin?.warnInvalidIdentity(anchorIdentity);
    if (!origin?.current) {
      origin?.destroy();
      return false;
    }
    const popup = renderer.createObject(root, {
                                          hostBounds: Qt.binding(() => root.bounds),
                                          hostScreen: Qt.binding(() => root.screen)
                                        });
    if (!popup) {
      origin.destroy();
      return false;
    }
    _tipOrigin = origin;
    tip = popup;
    popup.visibleChanged.connect(() => retireHiddenTip(popup));
    const direction = tooltipSide(options);
    const delay = tooltipDelay(options);
    popup.show(target, content, direction, delay, options?.fontFamily);
    return true;
  }

  function updateTooltip(item, content, target = undefined): bool {
    if (!tip || !tipCurrent || _tipOrigin.requester !== item || _tipOrigin.anchor !== (target ?? item) || !validContent(content))
      return false;
    tip.updateContent(content);
    return true;
  }

  function hideTooltip(item, target = undefined, options: var): bool {
    if (!tip || _tipOrigin?.requester !== item || _tipOrigin?.anchor !== (target ?? item))
      return false;
    if (options?.immediate || !tip.visible)
      retireTip();
    else
      tip.hide();
    return true;
  }

  function retireTip(): void {
    const popup = tip;
    const origin = _tipOrigin;
    _tipOrigin = null;
    tip = null;
    origin?.destroy();
    if (popup) {
      popup.retire();
      root.tipRetired();
    }
  }
}
