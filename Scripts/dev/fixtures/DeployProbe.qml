import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Keyboard
import qs.Services.UI

// Drives one scenario of deploy_probe.py, whose program stands in for the one that
// deploys a shortcut style. A scenario is a function of `scenarios`; it ends with finish().
Item {
  id: root
  required property var scenarios
  // More to wait for than the settings before the scenario starts
  property bool ready: true
  readonly property string scenario: Quickshell.env("DEPLOY_SCENARIO")
  property var results: ({})
  property var waiting: null
  property var reports: []
  property var toasts: []
  property bool started: false

  function expect(name: string, actual: var, expected: var): void {
    const passed = JSON.stringify(actual) === JSON.stringify(expected);
    results[name] = passed || {
      actual: actual ?? null,
      expected
    };
  }

  function waitFor(name: string, ready: var, next: var): void {
    waiting = {
      name,
      ready,
      next
    };
  }

  // Runs shell commands, for the files the stand-in looks at and for the profile
  function sh(command: string, next: var): void {
    program.command = ["bash", "-c", 'cd "$DEPLOY_ROOT" && ' + command];
    program.next = next;
    program.running = true;
  }

  // What the stand-in was asked for so far
  function deploys(): var {
    log.reload();
    return log.text().split("\n").filter(line => line);
  }

  function stored(name: string): var {
    section.path = Settings.overridesDir + name + ".json";
    section.reload();
    return JSON.parse(section.text() || "{}");
  }

  function lockSettings(next: var): void {
    sh('chmod 555 "$ATMOSPHERA_CONFIG_DIR/settings"', next);
  }

  function unlockSettings(next: var): void {
    sh('chmod 755 "$ATMOSPHERA_CONFIG_DIR/settings"', next);
  }

  function request(name: string, environment: string, options: var): string {
    return BindingsService.requestEnvironment(environment, (success, error) => reports.push(name + (success ? " done" : " failed")), options);
  }

  function status(id: string): string {
    return BindingsService.requestStatus(id).status;
  }

  function beginWell(next: var): void {
    BindingsService.init((environment, done) => done(true, ""));
    waitFor("the start of the shell is done", () => BindingsService.state === "Idle", next);
  }

  property int starts: 0
  property string startedWith: ""
  function failingStart(environment: string, done: var): void {
    starts++;
    startedWith = environment;
    done(false, "the start failed");
  }

  // The queue has nothing left, and the settings have no unsaved shortcut choice.
  function atRest(): bool {
    return BindingsService.state === "Idle" && BindingsService.queueCount === 0 && !Settings._bindingsUnresolved;
  }

  function finish(): void {
    report(0);
  }

  function report(code: int): void {
    console.log("DEPLOY_PROBE|" + JSON.stringify(results) + "|END");
    Qt.exit(code);
  }

  function attempt(action: var): void {
    try {
      action();
    } catch (error) {
      results[waiting?.name ?? "the scenario"] = String(error);
      report(2);
    }
  }

  Process {
    id: program
    property var next: null
    onExited: root.attempt(next)
  }

  FileView {
    id: log
    path: Quickshell.env("DEPLOY_ROOT") + "/log"
    blockAllReads: true
    printErrors: false
  }

  FileView {
    id: section
    blockAllReads: true
    printErrors: false
  }

  Connections {
    target: ToastService
    function onNotify(title: string, description: string): void {
      root.toasts.push([title, description]);
    }
  }

  Timer {
    interval: 30
    running: true
    repeat: true
    onTriggered: {
      if (!root.started) {
        root.started = Settings.isLoaded && I18n.isLoaded && root.ready;
        if (root.started)
          root.attempt(root.scenarios[root.scenario]);
      } else if (root.waiting) {
        root.attempt(() => {
          if (!root.waiting.ready())
            return;
          const reached = root.waiting;
          root.waiting = null;
          root.results[reached.name] = true;
          reached.next();
        });
      }
    }
  }

  // It only ends a run that will never get there.
  Timer {
    interval: 60000
    running: true
    onTriggered: {
      root.results[root.waiting?.name ?? "the services load"] = JSON.stringify([BindingsService.status, root.reports, root.toasts, root.deploys()]);
      root.report(2);
    }
  }
}
