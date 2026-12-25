import QtQuick
import Quickshell

// The runner mounts the rules file onto itself, so nothing can be renamed over it.
ShellRoot {
  id: root

  function checkRefused(name) {
    probe.check(page.failed && page.message.visible, name + " is reported as failed");
    probe.check(page.action("kept") === "block", name + " keeps the edit");
    probe.check(page.onDisk() === "", name + " left the file alone");
  }

  RulesPage {
    id: page
    probe: probe
  }

  NotificationProbe {
    id: probe
    useProducer: false
    steps: [["settings", () => page.ready, () => page.add("kept")], ["a refused rename", () => page.settled, () => {
      root.checkRefused("a refused rename");
      page.retry.activate();
    }], ["a refused retry", () => page.settled, () => root.checkRefused("a refused retry")]]
  }
}
