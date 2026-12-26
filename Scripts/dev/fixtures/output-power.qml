// Private shell for output-power-regression.py. Never imported by the
// production shell. Asks the generic backends for screen power.
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services.Compositor

ShellRoot {
  LabwcService {
    id: labwc
  }
  ExtWorkspaceService {
    id: generic
  }

  IpcHandler {
    target: "power"

    // One call for each word, without waiting in between.
    function set(backend: string, states: string): string {
      const service = backend === "labwc" ? labwc : generic;
      for (const state of states.split(" "))
        state === "on" ? service.turnOnMonitors() : service.turnOffMonitors();
      return "sent";
    }
  }
}
