import QtQuick
import qs.Commons

// Native host transport; the plugin API resolves the host before reaching here.
QtObject {
  id: root
  signal requested(var toast)
  signal consumed(var toast)

  function consumeAction(toast, current, trigger): void {
    root.consumed(toast);
    if (current()) {
      try {
        trigger();
      } catch (error) {
        Logger.w("HostToast", "Action failed:", String(error));
      }
    }
  }

  function show(request, current, output = null): bool {
    if (!current() || typeof request?.title !== "string" || !request.title)
      return false;
    const defaults = {
      notice: 3000,
      warning: 4000,
      error: 6000
    };
    const kind = request.kind;
    if (!Object.prototype.hasOwnProperty.call(defaults, kind))
      return false;
    let callback = typeof request.action?.onTriggered === "function" ? request.action.onTriggered : null;
    const toast = {
      title: request.title,
      description: typeof request.description === "string" ? request.description : "",
      icon: typeof request.icon === "string" ? request.icon : "",
      type: kind,
      output: output,
      duration: Number.isInteger(request.durationMs) && request.durationMs > 0 ? request.durationMs : defaults[kind],
      actionLabel: callback && typeof request.action.label === "string" ? request.action.label : "",
      current: current,
      actionCallback: callback ? function triggerOnce() {
        if (!callback)
          return;
        const trigger = callback;
        callback = null;
        root.consumeAction(toast, current, trigger);
      } : null
    };
    requested(toast);
    return true;
  }
}
