import Quickshell
import "../../Helpers/CommandGroup.js" as CommandGroup
import "../../Helpers/OwnedProcess.js" as OwnedProcess

// Runs a short Python program that only looks at files, one at a time. A new run
// replaces the one before it, which may be stuck on a file: that one ends with all
// it started and never answers. So does the last one when this object goes away.
Scope {
  id: root

  property var _run: null

  // argv follows `python3`. complete(result) gets a result of OwnedProcess.
  function run(argv: var, complete: var): void {
    stop();
    const run = {
      child: null
    };
    _run = run;
    const command = CommandGroup.command(Quickshell.shellDir, "end", ["timeout", "5", "python3"].concat(argv));
    const child = OwnedProcess.runGroup(root, command, result => {
      if (root._run !== run)
        return;
      root._run = null;
      complete(result);
    });
    // It can have failed already.
    if (_run === run)
      run.child = child;
  }

  function stop(): void {
    const run = _run;
    _run = null;
    if (run && run.child)
      OwnedProcess.stop(run.child);
  }
}
