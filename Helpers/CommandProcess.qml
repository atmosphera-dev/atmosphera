import Quickshell
import Quickshell.Io
import "CommandGroup.js" as CommandGroup

// Runs one command at a time and ends it together with everything it started,
// also when this object goes away.
Process {
  id: root

  // Whether jobs may stay behind when the command ends by itself.
  property bool leavesJobs: false
  // Stopped by its owner. It can still print until it is gone; that no longer counts.
  property bool retired: false

  stdinEnabled: true

  // Does nothing while a command runs. After retire(), the new command starts
  // once the old one is gone.
  function launch(argv: var): void {
    if (running && !retired)
      return;
    command = CommandGroup.command(Quickshell.shellDir, leavesJobs ? "leave" : "end", argv);
    running = true;
  }

  function retire(): void {
    if (running)
      retired = true;
    running = false;
  }

  onStarted: retired = false
}
