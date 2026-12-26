// Another client's view of the session, for idle-inhibitor-regression.py:
// whether the compositor lets it go idle.
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
  IdleMonitor {
    id: monitor
    timeout: 1
  }
  IpcHandler {
    target: "monitor"
    function idle(): string {
      return String(monitor.isIdle);
    }
  }
}
