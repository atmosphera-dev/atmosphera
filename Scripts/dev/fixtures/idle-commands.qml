import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Locker
import qs.Services.Power

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }
  Loader {
    active: bootstrap.ready
    sourceComponent: Component {
      ShellSession {}
    }
  }
  IpcHandler {
    target: "idleCommands"
    function state(): string {
      return JSON.stringify({
                              ready: bootstrap.ready && IdleService.nativeIdleMonitorAvailable,
                              seconds: IdleService.idleSeconds,
                              lock: LockOwnerService.snapshot().prehook
                            });
    }
  }
}
