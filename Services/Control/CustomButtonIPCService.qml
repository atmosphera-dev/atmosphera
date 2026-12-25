pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/CustomButtonActions.js" as Actions
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  // Must be called at startup to force singleton instantiation,
  // which registers the IpcHandler with the IPC system.
  function init() {
    Logger.i("CustomButtonIPCService", "Service started");
  }

  // Every loaded custom button, named or not. Names are read when a command arrives.
  property var _buttons: []

  function registerButton(button) {
    if (!_buttons.includes(button))
      _buttons = _buttons.concat([button]);
  }

  function unregisterButton(button) {
    _buttons = _buttons.filter(other => other !== button);
  }

  // Of several loaded buttons with this name the one loaded last answers, alone.
  function findButton(identifier) {
    return Actions.named(_buttons, identifier).pop() ?? null;
  }

  // The settings of the first button with this name, with defaults filled in, for
  // when no such button is loaded. The global bar comes last.
  function findButtonConfig(identifier) {
    const bars = Quickshell.screens.map(screen => Settings.getBarWidgetsForScreen(screen.name)).concat([Settings.data.bar.widgets]);
    const config = Actions.named(Actions.configured(bars), identifier)[0];
    return config ? Actions.withDefaults(config, BarWidgetRegistry.widgetMetadata["CustomButton"]) : null;
  }

  // Substitute $delta expressions in a command string
  function substituteWheelDelta(command, delta) {
    var normalizedDelta = delta > 0 ? 1 : -1;
    return command.replace(/\$delta([+\-*/]\d+)?/g, function (match, operation) {
      if (operation) {
        try {
          var operator = operation.charAt(0);
          var operand = parseInt(operation.substring(1));
          var result;
          switch (operator) {
          case '+':
            result = normalizedDelta + operand;
            break;
          case '-':
            result = normalizedDelta - operand;
            break;
          case '*':
            result = normalizedDelta * operand;
            break;
          case '/':
            result = Math.floor(normalizedDelta / operand);
            break;
          default:
            result = normalizedDelta;
          }
          return result.toString();
        } catch (e) {
          return normalizedDelta.toString();
        }
      } else {
        return normalizedDelta.toString();
      }
    });
  }

  function trigger(action, button) {
    if (!Actions.accepts(action, button))
      return false;
    if (action === "left")
      button.clicked();
    else if (action === "right")
      button.rightClicked();
    else if (action === "middle")
      button.middleClicked();
    else
      button.wheeled(Actions.wheelDelta(action));
    return true;
  }

  // For a button that is only known from its settings.
  function runCommand(action, config) {
    const command = Actions.command(action, config);
    if (command === "")
      return false;
    const delta = Actions.wheelDelta(action);
    Quickshell.execDetached(["sh", "-lc", delta ? substituteWheelDelta(command, delta) : command]);
    return true;
  }

  function perform(action, identifier) {
    const button = findButton(identifier);
    const config = button ? null : findButtonConfig(identifier);
    if (!button && !config)
      Logger.w("CustomButtonIPCService", `Button with identifier '${identifier}' not found`);
    else if (button ? trigger(action, button) : runCommand(action, config))
      Logger.i("CustomButtonIPCService", `Triggered '${action}' on button '${identifier}'${button ? "" : " (from settings)"}`);
    else
      Logger.w("CustomButtonIPCService", `Button '${identifier}' has no '${action}' action configured, or is in the other wheel mode`);
  }

  function refreshText(identifier) {
    const button = findButton(identifier);
    if (!button) {
      Logger.w("CustomButtonIPCService", `Button '${identifier}' is not currently loaded - refresh requires a live widget instance`);
    } else if (Actions.refreshable(button)) {
      button.runTextCommand();
      Logger.i("CustomButtonIPCService", `Triggered refresh (text command) on button '${identifier}'`);
    } else {
      Logger.w("CustomButtonIPCService", `Button '${identifier}' has no text command to refresh, or streams it`);
    }
  }

  // Custom button commands: cb <action> "identifier"
  IpcHandler {
    target: "cb"

    function left(identifier: string) {
      root.perform("left", identifier);
    }

    function right(identifier: string) {
      root.perform("right", identifier);
    }

    function middle(identifier: string) {
      root.perform("middle", identifier);
    }

    // Separate wheel mode
    function up(identifier: string) {
      root.perform("up", identifier);
    }

    function down(identifier: string) {
      root.perform("down", identifier);
    }

    // Unified wheel mode
    function wheel(identifier: string) {
      root.perform("wheel", identifier);
    }

    function refresh(identifier: string) {
      root.refreshText(identifier);
    }
  }

  // The same commands under the name `atmosphera custom` calls.
  IpcHandler {
    target: "custom"

    function left(identifier: string) {
      root.perform("left", identifier);
    }

    function right(identifier: string) {
      root.perform("right", identifier);
    }

    function middle(identifier: string) {
      root.perform("middle", identifier);
    }

    // Separate wheel mode
    function up(identifier: string) {
      root.perform("up", identifier);
    }

    function down(identifier: string) {
      root.perform("down", identifier);
    }

    // Unified wheel mode
    function wheel(identifier: string) {
      root.perform("wheel", identifier);
    }

    function refresh(identifier: string) {
      root.refreshText(identifier);
    }
  }
}
