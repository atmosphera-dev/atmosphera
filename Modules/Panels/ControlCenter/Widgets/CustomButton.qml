import QtQuick
import Quickshell
import "../../../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../../../Helpers/ShortcutChecks.js" as ShortcutChecks
import qs.Commons
import qs.Widgets

Item {
  id: root
  property alias tooltipApi: button.tooltipApi

  property string widgetId: "CustomButton"
  property var widgetSettings: null

  property string onClickedCommand: ""
  property string onRightClickedCommand: ""
  property string onMiddleClickedCommand: ""

  property string generalTooltipText: ""
  property bool enableOnStateLogic: false
  property bool showExecTooltip: true
  property bool _hasCustomTooltip: false

  property bool _isHot: false
  property string _activeStateIcon: ""
  property var _stateChecks: []

  // The refresh that owns the icon: its checks and fallback, captured when it
  // starts. A newer refresh replaces it, so results of an older one are dropped.
  property var _refresh: null
  property bool _checkRunning: false

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onWidgetSettingsChanged: applySettings()
  Component.onCompleted: applySettings()

  function applySettings() {
    const settings = widgetSettings || {};
    onClickedCommand = settings.onClicked || "";
    onRightClickedCommand = settings.onRightClicked || "";
    onMiddleClickedCommand = settings.onMiddleClicked || "";
    _stateChecks = ShortcutChecks.parseChecks(settings.stateChecksJson, message => Logger.e("CustomButton", message));
    generalTooltipText = settings.generalTooltipText || "";
    _hasCustomTooltip = generalTooltipText.trim() !== "";
    enableOnStateLogic = settings.enableOnStateLogic || false;
    showExecTooltip = settings.showExecTooltip !== undefined ? settings.showExecTooltip : true;
    updateState();
  }

  function fallbackIcon() {
    return widgetSettings?.icon || "heart";
  }

  function showState(icon, hot) {
    _activeStateIcon = icon;
    _isHot = hot;
  }

  // Requests close together become one refresh. The previous one loses the icon
  // now, not when the timer fires.
  function updateState() {
    _refresh = null;
    stateUpdateTimer.stop();
    if (!enableOnStateLogic || _stateChecks.length === 0)
      showState(fallbackIcon(), false);
    else
      stateUpdateTimer.restart();
  }

  Timer {
    id: stateUpdateTimer
    interval: 200
    onTriggered: root.startRefresh()
  }

  function startRefresh() {
    _refresh = {
      checks: _stateChecks,
      fallbackIcon: fallbackIcon()
    };
    // Otherwise the running check starts this refresh when it ends.
    if (!_checkRunning)
      runCheck(_refresh, 0);
  }

  // Checks run one at a time; the first that succeeds sets the icon.
  function runCheck(refresh, index) {
    if (index >= refresh.checks.length) {
      showState(refresh.fallbackIcon, false);
      return;
    }
    const check = refresh.checks[index];
    _checkRunning = true;
    OwnedProcess.run(root, ["sh", "-lc", check.command], null, result => {
      root._checkRunning = false;
      if (root._refresh !== refresh) {
        if (root._refresh)
          root.runCheck(root._refresh, 0);
        return;
      }
      if (result.success) {
        root.showState(check.icon || refresh.fallbackIcon, true);
        return;
      }
      if (result.exitCode === null)
        Logger.w("CustomButton", "State check did not run:", result.error);
      root.runCheck(refresh, index + 1);
    });
  }

  function _buildTooltipText() {
    // Build tooltip based on settings
    let tooltip = "";

    // If user set custom text, always show it
    // If no custom text and showExecTooltip is off, show i18n default
    if (_hasCustomTooltip) {
      tooltip = generalTooltipText;
    } else if (!showExecTooltip) {
      tooltip = I18n.tr("bar.custom-button.default-tooltip");
    }

    // Add command details if enabled
    if (showExecTooltip) {
      if (onClickedCommand) {
        tooltip += (tooltip ? "\n" : "") + I18n.tr("bar.custom-button.left-click-label") + `: ${onClickedCommand}`;
      }
      if (onRightClickedCommand) {
        tooltip += (tooltip ? "\n" : "") + I18n.tr("bar.custom-button.right-click-label") + `: ${onRightClickedCommand}`;
      }
      if (onMiddleClickedCommand) {
        tooltip += (tooltip ? "\n" : "") + I18n.tr("bar.custom-button.middle-click-label") + `: ${onMiddleClickedCommand}`;
      }
    }

    return tooltip;
  }

  AtmoIconButtonHot {
    id: button
    icon: _activeStateIcon
    hot: _isHot
    tooltipText: _buildTooltipText()
    onClicked: {
      if (onClickedCommand) {
        Quickshell.execDetached(["sh", "-lc", onClickedCommand]);
        updateState();
      }
    }
    onRightClicked: {
      if (onRightClickedCommand) {
        Quickshell.execDetached(["sh", "-lc", onRightClickedCommand]);
        updateState();
      }
    }
    onMiddleClicked: {
      if (onMiddleClickedCommand) {
        Quickshell.execDetached(["sh", "-lc", onMiddleClickedCommand]);
        updateState();
      }
    }
  }
}
