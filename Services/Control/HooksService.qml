pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/HookCompletion.js" as HookCompletion
import "../../Helpers/SessionHookQueue.js" as SessionHookQueue
import qs.Commons
import qs.Services.Locker
import qs.Services.Power
import qs.Services.Theming

Singleton {
  id: root

  // Hook connections for automatic script execution
  Connections {
    target: Settings.data.colorSchemes
    function onDarkModeChanged() {
      executeDarkModeHook(Settings.data.colorSchemes.darkMode);
    }
  }

  // Wallpaper hooks waiting for the theme generation their own change started
  property var _heldWallpaperHooks: []

  Connections {
    target: AppThemeService
    function onWallpaperThemed(screenName, path, generation) {
      if (TemplateProcessor.isUnderway(generation))
        root.holdWallpaperHook(screenName, path, generation);
      else
        root.executeWallpaperHook(path, screenName);
    }
  }

  // The same change announced twice runs its hook once.
  function holdWallpaperHook(screenName, path, generation) {
    const others = _heldWallpaperHooks.filter(hook => hook.generation !== generation || hook.screenName !== screenName);
    _heldWallpaperHooks = others.concat([
                                          {
                                            screenName: screenName,
                                            path: path,
                                            generation: generation
                                          }
                                        ]);
  }

  function releaseWallpaperHooks(generation) {
    const released = _heldWallpaperHooks.filter(hook => hook.generation === generation);
    _heldWallpaperHooks = _heldWallpaperHooks.filter(hook => hook.generation !== generation);
    for (const hook of released)
      executeWallpaperHook(hook.path, hook.screenName);
  }

  Connections {
    target: TemplateProcessor
    // However it ended: the hook is about the wallpaper, which did change.
    function onGenerationEnded(generation) {
      root.releaseWallpaperHooks(generation);
    }
    function onColorsGenerated() {
      root.executeColorGenerationHook();
    }
  }

  // Track performance mode state for hooks
  property bool wasPerformanceModeEnabled: false

  Connections {
    target: PowerProfileService
    function onAtmospheraPerformanceModeChanged() {
      const isEnabled = PowerProfileService.atmospheraPerformanceMode;

      // Detect enabled: was disabled, now enabled
      if (!wasPerformanceModeEnabled && isEnabled) {
        executePerformanceModeEnabledHook();
      }
      // Detect disabled: was enabled, now disabled
      if (wasPerformanceModeEnabled && !isEnabled) {
        executePerformanceModeDisabledHook();
      }
      wasPerformanceModeEnabled = isEnabled;
    }
  }

  // Execute wallpaper change hook
  function executeWallpaperHook(wallpaperPath, screenName) {
    const script = listenerCommandFor("wallpaperChange", "wallpaperChange");
    if (!script) {
      return;
    }

    try {
      const theme = Settings.data.colorSchemes.darkMode ? "dark" : "light";
      let command = script.replace(/\$1/g, wallpaperPath);
      command = command.replace(/\$2/g, screenName || "");
      command = command.replace(/\$3/g, theme);
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed wallpaper hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute wallpaper hook: ${e}`);
    }
  }

  // Execute dark mode change hook
  function executeDarkModeHook(isDarkMode) {
    const script = listenerCommandFor("darkModeChange", "darkModeChange");
    if (!script) {
      return;
    }

    try {
      const command = script.replace(/\$1/g, isDarkMode ? "true" : "false");
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed dark mode hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute dark mode hook: ${e}`);
    }
  }

  // Execute performance mode enabled hook
  function executePerformanceModeEnabledHook() {
    const script = listenerCommandFor("performanceModeEnabled", "performanceModeEnabled");
    if (!script) {
      return;
    }

    try {
      Quickshell.execDetached(["sh", "-lc", script]);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute performance mode enabled hook: ${e}`);
    }
  }

  // Execute performance mode disabled hook
  function executePerformanceModeDisabledHook() {
    const script = listenerCommandFor("performanceModeDisabled", "performanceModeDisabled");
    if (!script) {
      return;
    }

    try {
      Quickshell.execDetached(["sh", "-lc", script]);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute performance mode disabled hook: ${e}`);
    }
  }

  // Execute color generation hook
  function executeColorGenerationHook() {
    const script = listenerCommandFor("colorGeneration", "colorGeneration");
    if (!script) {
      return;
    }

    try {
      const theme = Settings.data.colorSchemes.darkMode ? "dark" : "light";
      const command = script.replace(/\$1/g, theme);
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed color generation hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute color generation hook: ${e}`);
    }
  }

  // Desktop click hooks — $1=screenName, $2=x, $3=y
  function executeDesktopLeftClickHook(screenName, x, y) {
    if (!Settings.data.hooks?.enabled)
      return;
    const script = Settings.data.hooks?.desktopLeftClick;
    if (!script || script === "")
      return;
    try {
      const command = script.replace(/\$1/g, screenName).replace(/\$2/g, String(x)).replace(/\$3/g, String(y));
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed desktop left click hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute desktop left click hook: ${e}`);
    }
  }

  function executeDesktopRightClickHook(screenName, x, y) {
    if (!Settings.data.hooks?.enabled)
      return;
    const script = Settings.data.hooks?.desktopRightClick;
    if (!script || script === "")
      return;
    try {
      const command = script.replace(/\$1/g, screenName).replace(/\$2/g, String(x)).replace(/\$3/g, String(y));
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed desktop right click hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute desktop right click hook: ${e}`);
    }
  }

  function executeDesktopMiddleClickHook(screenName, x, y) {
    if (!Settings.data.hooks?.enabled)
      return;
    const script = Settings.data.hooks?.desktopMiddleClick;
    if (!script || script === "")
      return;
    try {
      const command = script.replace(/\$1/g, screenName).replace(/\$2/g, String(x)).replace(/\$3/g, String(y));
      Quickshell.execDetached(["sh", "-lc", command]);
      Logger.d("HooksService", `Executed desktop middle click hook: ${command}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute desktop middle click hook: ${e}`);
    }
  }

  function listenerCommandFor(name, legacyName) {
    if (!Settings.data.hooks?.enabled)
      return "";
    try {
      const l = Settings.data.hooks?.listeners?.[name];
      if (l && l !== "")
        return l;
      const legacy = Settings.data.hooks?.[legacyName || name];
      if (legacy && typeof legacy === "string" && legacy !== "")
        return legacy;
    } catch (e) {}
    return "";
  }

  // ─── Handler infrastructure ───

  readonly property int handlerTimeoutMs: 5000
  // 0: no deadline. A session hook may back up, sync or unmount, and stopping
  // that early would be worse than a logout or shutdown that waits for it.
  property int sessionHookTimeoutMs: 0

  // Runs whose child is still alive, each with its own continuation.
  property var _runs: []

  Component {
    id: invocationComponent
    HookInvocation {}
  }

  function launchHook(label, script, timeoutMs, exclusive, proceed) {
    const run = {
      label: label,
      timeoutMs: timeoutMs,
      exclusive: exclusive,
      proceed: proceed || null,
      invocation: invocationComponent.createObject(root, {
                                                     command: ["sh", "-lc", script],
                                                     timeoutMs: timeoutMs
                                                   })
    };
    root._runs = root._runs.concat([run]);
    run.invocation.finished.connect(outcome => root.settleHook(run, outcome));
    run.invocation.start();
  }

  function settleHook(run, outcome) {
    if (root._runs.indexOf(run) === -1)
      return;
    root._runs = root._runs.filter(other => other !== run);
    run.invocation.destroy();
    if (outcome.state === HookCompletion.TIMED_OUT)
      Logger.w("HooksService", `Hook '${run.label}' stopped after its ${run.timeoutMs} ms limit`);
    else if (outcome.state !== HookCompletion.SUCCEEDED)
      Logger.w("HooksService", `Hook '${run.label}' ${outcome.state}` + (outcome.exitCode === null ? "" : ` (exit code ${outcome.exitCode})`));
    if (!run.proceed || !HookCompletion.shouldContinue(run.exclusive))
      return;
    try {
      run.proceed();
    } catch (e) {
      Logger.e("HooksService", `Action after hook '${run.label}' failed: ${e}`);
    }
  }

  // Nothing may act for a service that is gone. The children go with it.
  Component.onDestruction: root._runs = []

  // The idle commands from before the handlers. A saved one stays in use, before
  // the built-in action and never instead of it, until its handler has a command.
  function legacyIdleCommand(name): string {
    const key = {
      screenOffAction: "screenOffCommand",
      lockAction: "lockCommand",
      suspendAction: "suspendCommand"
    }[name];
    return key ? Settings.data.idle?.[key] || "" : "";
  }

  function handlerFor(name) {
    if (!Settings.data.hooks?.enabled) {
      return null;
    }
    try {
      const h = Settings.data.hooks?.handlers?.[name];
      if (h && h.command && h.command !== "") {
        return {
          command: h.command,
          exclusive: h.exclusive === true
        };
      }
      const legacy = legacyIdleCommand(name);
      if (legacy) {
        return {
          command: legacy,
          exclusive: false
        };
      }
    } catch (e) {
      // Schema not yet initialized — handler not configured
    }
    return null;
  }

  function runHandler(name, builtinCallback) {
    if (name === "lockAction") {
      LockOwnerService.requestLock("lock-handler", false);
      return;
    }
    const handler = handlerFor(name);
    if (!handler) {
      if (builtinCallback)
        builtinCallback();
      return;
    }

    Logger.i("HooksService", `Running handler '${name}'` + (handler.exclusive ? " (exclusive)" : ""));
    launchHook(name, handler.command, root.handlerTimeoutMs, handler.exclusive, builtinCallback);
  }

  // ─── Power requests and their blocking session hook (deprecated) ───

  property var _powerRequests: SessionHookQueue.idle()

  // The whole way of one power request: its handler, the session hook, then
  // machineAction. If findCustomAction returns a function, that one runs in its
  // turn instead of the hook and the machine action.
  function runPowerRequest(action, findCustomAction, machineAction) {
    const name = action + "Action";
    const asked = SessionHookQueue.ask(root._powerRequests, action, handlerFor(name)?.exclusive);
    advancePowerRequests(asked);
    runHandler(name, () => root.continuePowerRequest(asked.request, findCustomAction(), machineAction));
  }

  function continuePowerRequest(asked, customAction, machineAction) {
    const script = !customAction && Settings.data.hooks?.enabled ? Settings.data.hooks?.session : "";
    const next = SessionHookQueue.arrived(root._powerRequests, {
                                            serial: asked.serial,
                                            action: asked.action,
                                            script: script || "",
                                            proceed: customAction || machineAction
                                          });
    if (next.queue.ready && !next.start)
      Logger.i("HooksService", `Request for ${asked.action} waits for the session hook for ${next.queue.hook.action}`);
    advancePowerRequests(next);
  }

  function advancePowerRequests(next) {
    root._powerRequests = next.queue;
    const last = next.queue.asked;
    for (const request of next.dropped)
      Logger.i("HooksService", `Request for ${request.action} dropped, ${last.action} was asked for last` + (last.exclusive ? " (exclusive)" : ""));
    if (next.start)
      startSessionHook(next.start);
    else if (next.proceed)
      next.proceed.proceed();
  }

  // Without a script the request is ready at once, but it has waited its turn.
  function startSessionHook(request) {
    if (request.script === "") {
      settleSessionHook();
      return;
    }
    Logger.i("HooksService", `Executing session hook for ${request.action}`);
    launchHook("session " + request.action, `${request.script} ${request.action}`, root.sessionHookTimeoutMs, false, settleSessionHook);
  }

  function settleSessionHook() {
    advancePowerRequests(SessionHookQueue.settled(root._powerRequests));
  }

  // Execute startup hook
  function executeStartupHook() {
    const script = listenerCommandFor("startup", "startup");
    if (!script) {
      return;
    }

    try {
      Quickshell.execDetached(["sh", "-lc", script]);
      Logger.d("HooksService", `Executed startup hook: ${script}`);
    } catch (e) {
      Logger.e("HooksService", `Failed to execute startup hook: ${e}`);
    }
  }

  // Initialize the service
  function init() {
    Logger.i("HooksService", "Service started");
    Qt.callLater(() => {
      // Initialize performance mode state tracking
      wasPerformanceModeEnabled = PowerProfileService.atmospheraPerformanceMode;
      // Execute startup hook
      executeStartupHook();
    });
  }
}
