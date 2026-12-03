import QtQuick
import Quickshell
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
  property Item requester: null
  property Item anchor: null
  property var anchorIdentity: null
  readonly property bool tipCurrent: isTipCurrent()
  onTipCurrentChanged: retireStaleTip()
  onViewChanged: retireTip()
  onApiChanged: retireTip()
  onScreenChanged: retireTip()
  onGenerationChanged: retireTip()

  property Component renderer: Component {
    Tooltip {}
  }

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
    return current && Settings.data.ui.tooltipsEnabled && accepts(api, requester) && contains(anchor) && identity(anchor) === anchorIdentity;
  }

  function retireStaleTip(): void {
    if (!tipCurrent)
      retireTip();
  }

  function contains(item): bool {
    if (!(item instanceof Item) || !item.visible)
      return false;
    for (let candidate = item; candidate; candidate = candidate.parent) {
      if (candidate === view)
        return true;
    }
    return false;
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
    if (tip && requester === item && anchor === target && tipCurrent) {
      tip.updateContent(content);
      return true;
    }
    retireTip();
    requester = item;
    anchor = target;
    anchorIdentity = identity(target);
    const popup = renderer.createObject(root, {
                                          hostBounds: Qt.binding(() => root.bounds),
                                          hostScreen: Qt.binding(() => root.screen)
                                        });
    if (!popup)
      return false;
    tip = popup;
    popup.visibleChanged.connect(() => retireHiddenTip(popup));
    const direction = tooltipSide(options);
    const delay = tooltipDelay(options);
    popup.show(target, content, direction, delay, options?.fontFamily);
    return true;
  }

  function updateTooltip(item, content, target = undefined): bool {
    if (!tip || !tipCurrent || requester !== item || anchor !== (target ?? item) || !validContent(content))
      return false;
    tip.updateContent(content);
    return true;
  }

  function hideTooltip(item, target = undefined, options: var): bool {
    if (!tip || requester !== item || anchor !== (target ?? item))
      return false;
    if (options?.immediate || !tip.visible)
      retireTip();
    else
      tip.hide();
    return true;
  }

  function retireTip(): void {
    const popup = tip;
    tip = null;
    requester = null;
    anchor = null;
    anchorIdentity = null;
    if (popup)
      popup.retire();
  }
}
