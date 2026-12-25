#!/usr/bin/env python3
"""A dismissed session menu never runs its pending action.

Run only inside an assigned Wayland test VM:
  python3 -B Scripts/dev/session-menu-countdown-regression.py --workspace NEW_DISK_BACKED_DIR
The real SessionMenu runs in a disposable shell copy in which every session
command only records its name, so nothing can lock, suspend or power off.
"""
from full_shell_probe import probe_arguments, record_calls, run_probe

ACTIONS = ('lock', 'suspend', 'lockAndSuspend', 'hibernate', 'reboot', 'userspaceReboot',
           'rebootToUefi', 'logout', 'shutdown')

MEMBERS = r'''
  property var sessionMenu: null
  property var sessionActions: []
  property int sessionClosed: 0

  Connections {
    target: shellRoot.sessionMenu
    function onClosed() { shellRoot.sessionClosed++; }
  }

  // Each case starts from a fresh, fully presented menu.
  function sessionReady(countdown) {
    const menu = shellRoot.sessionMenu;
    if (menu.isPanelVisible && !menu.isClosing) {
      shellRoot.sessionActions = [];
      shellRoot.sessionClosed = 0;
      Settings.data.sessionMenu.enableCountdown = countdown;
      Settings.data.sessionMenu.countdownDuration = 1000;
      return true;
    }
    if (!menu.isPanelOpen)
      menu.open();
    return false;
  }

  function sessionResult(name, expected) {
    const actual = shellRoot.sessionActions.join(",");
    probeCheck(name, actual === expected, {actions: actual, closed: shellRoot.sessionClosed});
    return true;
  }
'''

STEPS = r'''
    () => {
      const menu = PanelService.getPanel("sessionMenuPanel", Quickshell.screens[0], false);
      if (!menu)
        return false;
      if (PanelService.openedPanel)
        PanelService.openedPanel.closeImmediately();
      // Slow the exit animation down so several ticks fall inside it.
      Settings.data.general.animationSpeed = 0.1;
      shellRoot.sessionMenu = menu;
      CompositorService.probeRecorder = name => shellRoot.sessionActions.push(name);
      return true;
    },
    // Accepted close with one tick left.
    () => sessionReady(true),
    () => {
      sessionMenu.startTimer("shutdown");
      sessionMenu.timeRemaining = 100;
      sessionMenu.close();
      probeCheck("close-withdraws-countdown", sessionMenu.isClosing && !sessionMenu.timerActive && sessionMenu.pendingAction === "");
      return true;
    },
    () => sessionClosed > 0 && sessionResult("closing-menu-does-not-act", ""),
    // Another panel takes the menu's place.
    () => sessionReady(true),
    () => {
      sessionMenu.startTimer("shutdown");
      sessionMenu.timeRemaining = 100;
      PanelService.getPanel("clockPanel", Quickshell.screens[0], false).open();
      return true;
    },
    () => sessionClosed > 0 && sessionResult("replaced-menu-does-not-act", ""),
    () => {
      PanelService.getPanel("clockPanel", Quickshell.screens[0], false).closeImmediately();
      return true;
    },
    () => sessionReady(true),
    () => {
      sessionMenu.startTimer("shutdown");
      sessionMenu.closeImmediately();
      probeCheck("immediate-close-withdraws-countdown", !sessionMenu.timerActive);
      return sessionResult("immediate-close-does-not-act", "");
    },
    // A reopened menu needs a new first click for the same action.
    () => sessionReady(true),
    () => {
      sessionMenu.startTimer("shutdown");
      sessionMenu.close();
      sessionMenu.open();
      sessionMenu.startTimer("shutdown");
      sessionResult("reopen-is-not-a-confirmation", "");
      probeCheck("reopen-starts-a-full-countdown", sessionMenu.timerActive && sessionMenu.timeRemaining === 1000, sessionMenu.timeRemaining);
      sessionMenu.cancelTimer();
      return true;
    },
    // Requests that arrive after the close was accepted.
    () => sessionReady(false),
    () => {
      sessionMenu.close();
      sessionMenu.startTimer("reboot");
      sessionMenu.executeAction("reboot");
      return sessionResult("closing-menu-accepts-no-request", "");
    },
    () => sessionClosed > 0,
    // A refused close keeps the countdown.
    () => sessionReady(true),
    () => {
      sessionMenu.closeAdmission = () => false;
      sessionMenu.startTimer("logout");
      sessionMenu.close();
      sessionMenu.closeAdmission = null;
      probeCheck("refused-close-keeps-countdown", sessionMenu.timerActive && sessionMenu.pendingAction === "logout");
      return true;
    },
    () => sessionClosed > 0 && sessionResult("countdown-acts-once", "logout"),
    () => sessionReady(true),
    () => {
      sessionMenu.startTimer("hibernate");
      sessionMenu.startTimer("hibernate");
      return sessionResult("second-click-acts-at-once", "hibernate");
    },
    () => sessionClosed > 0 && sessionResult("second-click-acts-once", "hibernate"),
    () => sessionReady(false),
    () => {
      // The action itself closes the menu and asks again.
      CompositorService.probeRecorder = name => {
        sessionActions.push(name);
        sessionMenu.close();
        sessionMenu.startTimer(name);
      };
      sessionMenu.startTimer("lock");
      return true;
    },
    () => sessionClosed > 0 && sessionResult("reentrant-close-acts-once", "lock")
'''

EXPECTED = ['close-withdraws-countdown', 'closing-menu-does-not-act', 'replaced-menu-does-not-act',
            'immediate-close-withdraws-countdown', 'immediate-close-does-not-act', 'reopen-is-not-a-confirmation',
            'reopen-starts-a-full-countdown', 'closing-menu-accepts-no-request', 'refused-close-keeps-countdown',
            'countdown-acts-once', 'second-click-acts-at-once', 'second-click-acts-once', 'reentrant-close-acts-once']


def inert_commands(shell):
    path = shell / 'Services/Compositor/CompositorService.qml'
    path.write_text(record_calls(path.read_text(), ACTIONS))


if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import qs.Services.Compositor\n', edit=inert_commands))
