#!/usr/bin/env python3
"""Overlapping handler and session hook runs, with real children, in the VM."""
from session_ownership_support import arguments, finish, run_case


FILES = ('Services/Control/HooksService.qml', 'Services/Control/HookInvocation.qml', 'Helpers/HookCompletion.js',
         'Helpers/SessionHookQueue.js')
STUBS = {
    'Commons/Settings.qml': '''pragma Singleton
import QtQuick
QtObject {
  property QtObject data: QtObject {
    property var hooks: ({})
    property var idle: ({})
    property QtObject colorSchemes: QtObject {
      property bool darkMode: false
      property bool useWallpaperColors: false
      property string monitorForColors: ""
    }
  }
}
''',
    'Services/Power/PowerProfileService.qml': 'pragma Singleton\nimport QtQuick\n'
        'QtObject { property bool atmospheraPerformanceMode: false }\n',
    'Services/Locker/LockOwnerService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {\n'
        '  property var requests: []\n'
        '  function requestLock(reason, suspend) { requests = requests.concat([[reason, suspend]]); }\n}\n',
    'Services/Theming/TemplateProcessor.qml': 'pragma Singleton\nimport QtQuick\nQtObject {\n'
        '  signal colorsGenerated\n  signal generationEnded(int generation)\n'
        '  function isUnderway(generation) { return generation > 0; }\n}\n',
    'Services/Theming/AppThemeService.qml': 'pragma Singleton\nimport QtQuick\n'
        'QtObject { signal wallpaperThemed(string screenName, string path, int generation) }\n',
    'Services/UI/WallpaperService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {}\n',
}

HARNESS = r'''
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Control
import qs.Services.Locker
import qs.Services.Theming
import qs.Services.UI

ShellRoot {
  id: root
  property var events: []
  property string log: ""
  property bool read: false

  function note(event) { events = events.concat([event]); }
  function seen(event) { return events.indexOf(event) !== -1; }
  // A child that ends with the given code once its own barrier is released.
  function held(name, code) { return `echo ${name}-ready >> "$CASE_WORK/log"; read go < "$CASE_WORK/${name}"; exit ${code}`; }
  function release(name) { sequence.shell(`echo go > "$CASE_WORK/${name}"`); }
  function configure(handlers, session, listeners) {
    Settings.data.hooks = {enabled: true, handlers: handlers, session: session || "", listeners: listeners || {}};
  }
  function readLog(done) {
    read = false;
    sequence.shell(`cat "$CASE_WORK/log" 2>/dev/null`, text => { log = text; read = true; if (done) done(); });
  }
  function logged(text) { return `echo ${text} >> "$CASE_WORK/idle"`; }
  // What logged commands wrote since the last time.
  function readIdle() {
    read = false;
    sequence.shell(`cat "$CASE_WORK/idle" 2>/dev/null; rm -f "$CASE_WORK/idle"`, text => { log = text; read = true; });
  }
  // One barrier per held child, and a session hook that waits at the one named by its action.
  function prepare() {
    read = false;
    sequence.shell(`cd "$CASE_WORK" && mkfifo a b c shutdown reboot rebootToUefi && printf '%s\n' 'echo "start $1" >> "$CASE_WORK/sessions"; read go < "$CASE_WORK/$1"; echo "end $1" >> "$CASE_WORK/sessions"' > session.sh`, () => read = true);
  }
  readonly property string session: `sh "$CASE_WORK/session.sh"`
  // One power request as CompositorService makes it.
  function power(action, custom, carry) {
    HooksService.runPowerRequest(action, () => custom || null, carry || (() => note(action)));
  }
  // No handler or hook is left, so nothing can follow any more.
  function quiet() { return HooksService._runs.length === 0; }
  function readSessions(command) {
    read = false;
    sequence.shell(`${command}; cat "$CASE_WORK/sessions"`, text => { log = text; read = true; });
  }
'''

SERVICE = HARNESS + r'''
  Sequence {
    id: sequence
    steps: [
      {
        name: "barriers",
        run: () => root.prepare(),
        until: () => root.read
      },
      {
        name: "overlapping handlers",
        run: () => {
          root.configure({screenOffAction: {command: root.held("a", 1), exclusive: true}, suspendAction: {command: root.held("b", 0)}});
          HooksService.runHandler("screenOffAction", () => root.note("screenOff"));
          HooksService.runHandler("suspendAction", () => root.note("suspend"));
          // Later edits belong to later runs only.
          root.configure({suspendAction: {command: "exit 0", exclusive: true}});
          root.release("b");
        },
        until: () => root.seen("suspend"),
        then: () => sequence.equal("only the settled handler's action runs", root.events, ["suspend"])
      },
      {
        name: "failed exclusive handler",
        run: () => { root.release("a"); root.read = false; sequence.shell("sleep 0.5", () => root.read = true); },
        until: () => root.read,
        then: () => sequence.equal("a failed exclusive handler keeps its action suppressed", root.events, ["suspend"])
      },
      {
        name: "same handler twice",
        run: () => {
          root.events = [];
          root.configure({hibernateAction: {command: root.held("a", 3)}});
          HooksService.runHandler("hibernateAction", () => root.note("first"));
          root.configure({hibernateAction: {command: root.held("b", 0)}});
          HooksService.runHandler("hibernateAction", () => root.note("second"));
          root.release("b");
        },
        until: () => root.seen("second"),
        then: () => { sequence.equal("the second run settles alone", root.events, ["second"]); root.release("a"); }
      },
      {
        name: "first of the same handler",
        until: () => root.seen("first"),
        then: () => sequence.equal("each run continues exactly once", root.events, ["second", "first"])
      },
      {
        name: "power requests during a session hook",
        run: () => {
          root.events = [];
          root.configure({}, root.session);
          for (const action of ["shutdown", "reboot", "rebootToUefi"])
            root.power(action);
          root.readSessions(`until [ -s "$CASE_WORK/sessions" ]; do sleep 0.05; done; sleep 0.5`);
        },
        until: () => root.read,
        then: () => sequence.equal("newer requests neither run beside the hook nor stop it", [root.log, root.events], ["start shutdown\n", []])
      },
      {
        name: "last power request",
        run: () => { root.release("shutdown"); root.release("rebootToUefi"); },
        until: () => root.seen("rebootToUefi") && root.quiet(),
        then: () => {
          sequence.check("a request in between is dropped with a log line", Logger.lines.some(line => line.includes("reboot dropped, rebootToUefi was asked for last")));
          root.readSessions("true");
        }
      },
      {
        name: "order of the session hooks",
        until: () => root.read,
        then: () => sequence.equal("only the last choice is carried out, after all hook work", [root.log, root.events],
                                   ["start shutdown\nend shutdown\nstart rebootToUefi\nend rebootToUefi\n", ["rebootToUefi"]])
      },
      {
        name: "return to the running power request",
        run: () => {
          root.events = [];
          for (const action of ["shutdown", "reboot", "shutdown"])
            root.power(action);
          root.release("shutdown");
        },
        until: () => root.seen("shutdown") && root.quiet(),
        then: () => root.readSessions("sleep 0.5")
      },
      {
        name: "hooks of the repeated request",
        until: () => root.read,
        then: () => sequence.equal("shutdown, reboot, shutdown is one hook run and one shutdown", [root.log.split("\n").slice(4), root.events], [["start shutdown", "end shutdown", ""], ["shutdown"]])
      },
      {
        name: "slow handler of an older power request",
        run: () => {
          root.events = [];
          root.configure({shutdownAction: {command: root.held("a", 0)}, rebootAction: {command: "exit 0"}}, root.session);
          root.power("shutdown");
          root.power("reboot");
          root.readSessions(`until [ "$(tail -n 1 "$CASE_WORK/sessions")" = "start reboot" ]; do sleep 0.05; done; echo go > "$CASE_WORK/a"; sleep 0.5`);
        },
        until: () => root.read,
        then: () => { sequence.equal("nothing is carried out during the hook", root.events, []); root.release("reboot"); }
      },
      {
        name: "action after the slow handler",
        until: () => root.seen("reboot") && root.quiet(),
        then: () => sequence.equal("the last choice counts, not the last handler to end", root.events, ["reboot"])
      },
      {
        name: "hook that ends before the newer request's handler",
        run: () => {
          root.events = [];
          root.configure({rebootAction: {command: root.held("a", 0)}}, root.session);
          root.power("shutdown");
          root.power("reboot");
          root.readSessions(`echo go > "$CASE_WORK/shutdown"; until [ "$(tail -n 1 "$CASE_WORK/sessions")" = "end shutdown" ]; do sleep 0.05; done; sleep 0.5`);
        },
        until: () => root.read,
        then: () => { sequence.equal("the older action is not carried out", root.events, []); root.release("a"); root.release("reboot"); }
      },
      {
        name: "newer request after its handler",
        until: () => root.seen("reboot") && root.quiet(),
        then: () => sequence.equal("the newer one follows", root.events, ["reboot"])
      },
      {
        name: "older requests without a session hook",
        run: () => {
          root.events = [];
          root.read = false;
          root.configure({shutdownAction: {command: root.held("a", 0)}, rebootToUefiAction: {command: root.held("b", 0)}, rebootAction: {command: "exit 0", exclusive: true}});
          root.power("shutdown", () => root.note("custom shutdown"));
          root.power("rebootToUefi");
          root.power("reboot");
          sequence.shell(`echo go > "$CASE_WORK/a"; echo go > "$CASE_WORK/b"`, () => root.read = true);
        },
        until: () => root.read && root.quiet(),
        then: () => sequence.equal("an exclusive handler is the last choice, so no older command or action runs", root.events, [])
      },
      {
        name: "custom command during a session hook",
        run: () => {
          root.events = [];
          root.configure({}, root.session);
          root.power("shutdown");
          root.power("reboot", () => root.note("custom reboot"));
          root.readSessions(`until [ "$(tail -n 1 "$CASE_WORK/sessions")" = "start shutdown" ]; do sleep 0.05; done; sleep 0.5; : > "$CASE_WORK/sessions"`);
        },
        until: () => root.read,
        then: () => { sequence.equal("it waits for the hook", root.events, []); root.release("shutdown"); }
      },
      {
        name: "custom command after the session hook",
        until: () => root.seen("custom reboot") && root.quiet(),
        then: () => root.readSessions("true")
      },
      {
        name: "hooks of the custom command",
        until: () => root.read,
        then: () => sequence.equal("it runs alone, without a session hook of its own", [root.log, root.events], ["end shutdown\n", ["custom reboot"]])
      },
      {
        name: "running action asked for again with an exclusive handler",
        run: () => {
          root.events = [];
          root.power("shutdown");
          root.power("reboot");
          root.configure({shutdownAction: {command: "exit 1", exclusive: true}}, root.session);
          root.power("shutdown");
          root.release("shutdown");
        },
        until: () => root.quiet(),
        then: () => sequence.equal("the exclusive handler replaces the older run too", root.events, [])
      },
      {
        name: "custom command for the action whose hook runs",
        run: () => {
          root.events = [];
          root.configure({}, root.session);
          root.power("shutdown");
          root.power("shutdown", () => root.note("custom shutdown"));
          root.release("shutdown");
        },
        until: () => root.quiet(),
        then: () => sequence.equal("the repeat is carried out its own way", root.events, ["custom shutdown"])
      },
      {
        name: "hook that ends before the repeat's handler",
        run: () => {
          root.events = [];
          root.configure({}, root.session);
          root.power("shutdown", null, () => root.note("first"));
          root.configure({shutdownAction: {command: root.held("a", 0)}}, root.session);
          root.power("shutdown", null, () => root.note("repeat"));
          root.readSessions(`: > "$CASE_WORK/sessions"; echo go > "$CASE_WORK/shutdown"; until grep -q end "$CASE_WORK/sessions"; do sleep 0.05; done; sleep 0.5; : > "$CASE_WORK/sessions"`);
        },
        until: () => root.read,
        then: () => { sequence.equal("nothing is carried out during the handler", root.events, []); root.release("a"); }
      },
      {
        name: "repeat after its handler",
        until: () => root.quiet(),
        then: () => root.readSessions("true")
      },
      {
        name: "hooks of the repeat",
        until: () => root.read,
        then: () => sequence.equal("it goes on without a second hook run", [root.log, root.events], ["", ["repeat"]])
      },
      {
        name: "power request without a hook during a session hook",
        run: () => {
          root.events = [];
          root.configure({}, root.session);
          root.power("shutdown");
          root.configure({}, "");
          root.power("reboot");
          sequence.equal("it waits as well", root.events, []);
          root.release("shutdown");
        },
        until: () => root.seen("reboot"),
        then: () => {
          sequence.equal("and replaces the older one", root.events, ["reboot"]);
          root.power("shutdown");
          sequence.equal("nothing is left waiting", root.events, ["reboot", "shutdown"]);
        }
      },
      {
        name: "handler that ends during another's session hook",
        run: () => {
          root.events = [];
          root.configure({rebootAction: {command: "exit 0"}, screenOffAction: {command: "exit 0"}}, root.session);
          root.power("reboot");
          HooksService.runHandler("screenOffAction", () => root.note("screenOff"));
        },
        until: () => root.seen("screenOff"),
        then: () => { sequence.equal("the nested hook still holds its action", root.events, ["screenOff"]); root.release("reboot"); }
      },
      {
        name: "nested session hook",
        until: () => root.seen("reboot"),
        then: () => sequence.equal("the nested action follows its hook", root.events, ["screenOff", "reboot"])
      },
      {
        name: "throwing action",
        run: () => {
          root.events = [];
          root.configure({suspendAction: {command: "exit 0"}, hibernateAction: {command: "exit 0"}});
          HooksService.runHandler("suspendAction", () => { root.note("throws"); throw new Error("fixture"); });
          HooksService.runHandler("hibernateAction", () => HooksService.runHandler("suspendAction", () => root.note("nested")));
        },
        until: () => root.seen("nested") && root.seen("throws"),
        then: () => sequence.equal("a throwing action runs once and blocks nothing", root.events.slice().sort(), ["nested", "throws"])
      },
      {
        name: "timeout",
        run: () => {
          root.events = [];
          root.configure({suspendAction: {command: `trap 'echo stopped >> "$CASE_WORK/stop"; exit 0' TERM; while :; do sleep 0.1; done`},
                          hibernateAction: {command: root.held("c", 0)}});
          HooksService.runHandler("suspendAction", () => sequence.shell(`echo continued >> "$CASE_WORK/stop"`, () => root.note("suspend")));
          root.read = false;
        },
        until: () => root.seen("suspend"),
        then: () => sequence.shell(`cat "$CASE_WORK/stop"`, text => { root.log = text; root.read = true; })
      },
      {
        name: "timeout order",
        until: () => root.read,
        then: () => sequence.equal("a timed-out handler has ended before its action runs", root.log, "stopped\ncontinued\n")
      },
      {
        name: "stubborn handler",
        run: () => {
          root.events = [];
          root.read = false;
          root.configure({suspendAction: {command: `echo $$ > "$CASE_WORK/pid"; trap '' TERM; while :; do sleep 0.1; done`}});
          HooksService.runHandler("suspendAction", () => sequence.shell(`kill -0 $(cat "$CASE_WORK/pid") 2>/dev/null && echo alive || echo gone`,
                                                                        text => { root.log = text.trim(); root.note("suspend"); }));
        },
        until: () => root.seen("suspend"),
        then: () => sequence.equal("a handler that ignores the request is killed first", root.log, "gone")
      },
      {
        name: "exclusive handlers",
        run: () => {
          root.events = [];
          root.read = false;
          const stuck = "while :; do sleep 0.1; done";
          root.configure({shutdownAction: {command: "exit 0", exclusive: true}, rebootAction: {command: "exit 1", exclusive: true},
                          suspendAction: {command: stuck, exclusive: true}, hibernateAction: {command: stuck}});
          for (const name of ["shutdownAction", "rebootAction", "suspendAction", "hibernateAction"])
            HooksService.runHandler(name, () => root.note(name));
        },
        // Started last with the same deadline, so the exclusive one has timed out too.
        until: () => root.seen("hibernateAction"),
        then: () => sequence.shell("sleep 0.5", () => root.read = true)
      },
      {
        name: "exclusive outcomes",
        until: () => root.read,
        then: () => sequence.equal("no built-in follows an exclusive success, failure or timeout", root.events, ["hibernateAction"])
      },
      {
        name: "session hook that outlasts a handler's limit",
        run: () => {
          root.events = [];
          root.read = false;
          sequence.equal("only handlers have a limit", [HooksService.handlerTimeoutMs, HooksService.sessionHookTimeoutMs], [5000, 0]);
          root.configure({suspendAction: {command: "while :; do sleep 0.1; done"}}, `read go < "$CASE_WORK/shutdown"; echo finished >> "$CASE_WORK/session-end" #`);
          root.power("shutdown", null, () => {
            root.note("shutdown");
            sequence.shell(`cat "$CASE_WORK/session-end"`, text => { root.log = text; root.read = true; });
          });
          HooksService.runHandler("suspendAction", () => root.note("suspend"));
        },
        // The handler started later, so its timeout is also past for the session hook.
        until: () => root.seen("suspend"),
        then: () => sequence.equal("the shutdown still waits for its hook", root.events, ["suspend"])
      },
      {
        name: "end of the long session hook",
        run: () => root.release("shutdown"),
        until: () => root.read,
        then: () => sequence.equal("the hook finishes and the shutdown follows", [root.log, root.events], ["finished\n", ["suspend", "shutdown"]])
      },
      {
        name: "stuck session hook with a limit",
        run: () => {
          root.events = [];
          root.read = false;
          // Short, but long enough for a login shell to install the trap.
          HooksService.sessionHookTimeoutMs = 2000;
          root.configure({}, `trap 'echo stopped >> "$CASE_WORK/session-stop"; exit 0' TERM; while :; do sleep 0.1; done #`);
          root.power("shutdown", null, () => {
            root.note("shutdown");
            sequence.shell(`echo continued >> "$CASE_WORK/session-stop"; cat "$CASE_WORK/session-stop"`, text => { root.log = text; root.read = true; });
          });
        },
        until: () => root.read,
        then: () => {
          sequence.equal("a stuck session hook has ended before the shutdown goes on", root.log, "stopped\ncontinued\n");
          sequence.equal("the shutdown goes on once", root.events, ["shutdown"]);
          sequence.check("a warning names the action and the limit", Logger.lines.some(line => line.startsWith("w ") && line.includes("session shutdown") && line.includes("2000 ms")));
        }
      },
      {
        name: "saved idle commands",
        run: () => {
          root.events = [];
          root.read = false;
          root.configure({});
          Settings.data.idle = {screenOffCommand: root.logged("old screenOff"), lockCommand: root.logged("old lock"), suspendCommand: root.logged("old suspend")};
          HooksService.runHandler("screenOffAction", () => {
            root.note("screenOff");
            HooksService.runHandler("suspendAction", () => { root.note("suspend"); root.readIdle(); });
          });
        },
        until: () => root.read,
        then: () => {
          sequence.equal("a saved idle command runs once, before its action", [root.log, root.events], ["old screenOff\nold suspend\n", ["screenOff", "suspend"]]);
          sequence.equal("the lock owner gets the saved lock command", HooksService.handlerFor("lockAction"), {command: root.logged("old lock"), exclusive: false});
          sequence.equal("no other action has one", [HooksService.handlerFor("rebootAction"), HooksService.legacyIdleCommand("rebootAction")], [null, ""]);
        }
      },
      {
        name: "saved idle command and a handler",
        run: () => {
          root.events = [];
          root.read = false;
          root.configure({suspendAction: {command: root.logged("new suspend")}, screenOffAction: {command: "", exclusive: true}});
          HooksService.runHandler("suspendAction", () => {
            root.note("suspend");
            HooksService.runHandler("screenOffAction", () => { root.note("screenOff"); root.readIdle(); });
          });
        },
        until: () => root.read,
        then: () => sequence.equal("the handler's command replaces the saved one, which never replaces the action", [root.log, root.events],
                                   ["new suspend\nold screenOff\n", ["suspend", "screenOff"]])
      },
      {
        name: "saved idle command without hooks",
        run: () => {
          root.events = [];
          root.read = false;
          Settings.data.hooks = {enabled: false};
          HooksService.runHandler("suspendAction", () => { root.note("suspend"); root.readIdle(); });
        },
        until: () => root.read,
        then: () => {
          sequence.equal("with hooks off only the action runs", [root.log, root.events], ["", ["suspend"]]);
          Settings.data.idle = {};
        }
      },
      {
        name: "no handler",
        run: () => {
          root.events = [];
          root.configure({});
          HooksService.runHandler("suspendAction", () => root.note("suspend"));
          HooksService.runHandler("lockAction", () => root.note("lock"));
        },
        then: () => {
          sequence.equal("an unconfigured action runs at once", root.events, ["suspend"]);
          sequence.equal("lock requests keep their own owner", LockOwnerService.requests, [["lock-handler", false]]);
        }
      }
    ]
  }
}
'''

WALLPAPER = HARNESS + r'''
  // Reads what the wallpaper and color hooks wrote, once this line is there.
  function readHookOutput(line) {
    read = false;
    sequence.shell(`for i in $(seq 300); do grep -qx '${line}' "$CASE_WORK/wallpaper" 2>/dev/null && break; sleep 0.05; done; sleep 0.5; cat "$CASE_WORK/wallpaper"`,
                   text => { log = text; read = true; });
  }

  Sequence {
    id: sequence
    steps: [
      {
        name: "barriers",
        run: () => root.prepare(),
        until: () => root.read
      },
      {
        name: "replaced wallpaper colors during two session hooks",
        run: () => {
          root.configure({}, root.session, {wallpaperChange: `echo $1 $2 >> "$CASE_WORK/wallpaper"`,
                                                            colorGeneration: `echo colors >> "$CASE_WORK/wallpaper"`});
          root.power("shutdown");
          root.power("reboot");
          AppThemeService.wallpaperThemed("TEST", "/fixture.png", 2);
          AppThemeService.wallpaperThemed("TEST", "/fixture.png", 2);
          TemplateProcessor.generationEnded(1);
          sequence.equal("the wallpaper hook waits for its own colors, once", HooksService._heldWallpaperHooks.length, 1);
          TemplateProcessor.generationEnded(2);
          root.readHookOutput("/fixture.png TEST");
        },
        until: () => root.read,
        then: () => sequence.equal("the wallpaper hook runs, no power action does", [root.log, root.events], ["/fixture.png TEST\n", []])
      },
      {
        name: "power action after the released wallpaper hook",
        run: () => { root.release("shutdown"); root.release("reboot"); },
        until: () => root.seen("reboot"),
        then: () => sequence.equal("the last power action follows its hook", root.events, ["reboot"])
      },
      {
        name: "later colors",
        run: () => { TemplateProcessor.colorsGenerated(); root.readHookOutput("colors"); },
        until: () => root.read,
        then: () => sequence.equal("later colors repeat neither the wallpaper hook nor an action", [root.log, root.events],
                                   ["/fixture.png TEST\ncolors\n", ["reboot"]])
      }
    ]
  }
}
'''

INVOCATION = r'''
import QtQuick
import Quickshell
import qs.Services.Control
import "Helpers/HookCompletion.js" as HookCompletion
import "Helpers/SessionHookQueue.js" as Queue

ShellRoot {
  id: root
  property var outcomes: ({})
  property var destroyed: null
  property bool waited: false

  Component { id: factory; HookInvocation {} }

  function launch(name, command) {
    const invocation = factory.createObject(root, {command: command});
    invocation.finished.connect(outcome => root.outcomes = Object.assign({}, root.outcomes, {[name]: (root.outcomes[name] || []).concat([outcome.state])}));
    invocation.start();
    return invocation;
  }

  Sequence {
    id: sequence
    steps: [
      {
        name: "completion policy",
        then: () => {
          const ended = (timedOut, code, status) => HookCompletion.exited(timedOut, code, status).state;
          sequence.equal("states", [ended(false, 0, 0), ended(false, 2, 0), ended(false, 0, 1), ended(true, 0, 0)],
                         ["succeeded", "failed", "failed", "timed-out"]);
          sequence.equal("only a non-exclusive hook continues", [HookCompletion.shouldContinue(false), HookCompletion.shouldContinue(true)], [true, false]);
        }
      },
      {
        name: "session hook queue",
        then: () => {
          // Requests by number: action, and whether it has an exclusive handler or a custom command.
          // Steps: a1 asks request 1, e1 ends its handler, h ends the running hook, * all that still run.
          const off = {action: "shutdown"}, on = {action: "reboot"};
          const exclusive = request => Object.assign({exclusive: true}, request), custom = request => Object.assign({custom: true}, request);
          const take = (state, next, seen) => {
            const now = {queue: next.queue, running: state.running, trace: state.trace.concat(seen)};
            if (next.start?.custom) // no hook of its own, as in HooksService
              return take(now, Queue.settled(now.queue), []);
            if (next.start)
              return Object.assign(now, {running: next.start.serial, trace: now.trace.concat("hook" + next.start.serial)});
            return next.proceed ? Object.assign(now, {trace: now.trace.concat("do" + next.proceed.serial)}) : now;
          };
          const step = (state, requests, name) => {
            const serial = Number(name[1]), request = requests[serial - 1];
            if (name[0] === "a")
              return take(state, Queue.ask(state.queue, request.action, request.exclusive), []);
            if (name[0] === "e") // an exclusive handler ends without arriving
              return request.exclusive ? state : take(state, Queue.arrived(state.queue, Object.assign({serial: serial}, request)), []);
            if (name === "*")
              return state.running ? step(step(state, requests, "h"), requests, "*") : state;
            return state.running ? take(Object.assign({}, state, {running: 0}), Queue.settled(state.queue), ["end" + state.running]) : state;
          };
          const start = {queue: Queue.idle(), running: 0, trace: []};
          const play = (order, ...requests) => order.split(" ").reduce((state, name) => step(state, requests, name), start).trace.join(" ");

          // Every order of a first shutdown with its hook and a second request.
          const seconds = {same: off, other: on, "exclusive same": exclusive(off), "exclusive other": exclusive(on), "custom same": custom(off), "custom other": custom(on)};
          const late = "hook2 end2 do2";
          const table = {
            "a1 e1 h a2 e2 *": ["hook1 end1 do1 " + late, "hook1 end1 do1 " + late, "hook1 end1 do1", "hook1 end1 do1", "hook1 end1 do1 do2", "hook1 end1 do1 do2"],
            "a1 e1 a2 h e2 *": ["hook1 end1 do2", "hook1 end1 " + late, "hook1 end1", "hook1 end1", "hook1 end1 do2", "hook1 end1 do2"],
            "a1 e1 a2 e2 h *": ["hook1 end1 do2", "hook1 end1 " + late, "hook1 end1", "hook1 end1", "hook1 end1 do2", "hook1 end1 do2"],
            "a1 a2 e1 e2 *": [late, late, "", "", "do2", "do2"],
            "a1 a2 e2 e1 *": [late, late, "", "", "do2", "do2"],
            "a1 a2 e2 * e1": [late, late, "", "", "do2", "do2"]
          };
          for (const order in table)
            sequence.equal(order + " with a second request " + Object.keys(seconds).join(", "), Object.values(seconds).map(second => play(order, off, second)), table[order]);

          sequence.equal("a return to the running action waits for its own handler, and its hook is not run again",
                         [play("a1 e1 a2 e2 a3 h", off, on, off), play("a1 e1 a2 e2 a3 h e3", off, on, off)], ["hook1 end1", "hook1 end1 do3"]);
          sequence.equal("an older custom command that waited is replaced by the new one", play("a1 e1 a2 e2 a3 h e3 *", on, custom(off), custom(off)), "hook1 end1 do3");
          sequence.equal("a finished hook is forgotten once another action is asked for", play("a1 e1 a2 h a3 a4 e4 *", off, off, on, off), "hook1 end1 hook4 end4 do4");
          sequence.equal("or an exclusive handler took over", play("a1 e1 a2 h a3 a4 e4 *", off, off, exclusive(off), off), "hook1 end1 hook4 end4 do4");
          sequence.equal("each replaced request is reported once", [Queue.ask(Queue.arrived(Queue.ask(Queue.idle(), "shutdown").queue, {serial: 1, action: "shutdown"}).queue, "reboot").dropped,
                                                                    Queue.arrived(Queue.ask(Queue.ask(Queue.idle(), "shutdown").queue, "reboot").queue, {serial: 1, action: "shutdown"}).dropped].map(list => list?.map(request => request.serial)),
                         [[1], [1]]);

          // The rule itself, for every order of three requests of every kind.
          const kinds = [off, on, exclusive(off), exclusive(on), custom(off), custom(on)];
          const broken = [];
          let orders = 0;
          const explore = (state, requests, asked, pending, path) => {
            const choices = (asked < 3 ? ["a" + (asked + 1)] : []).concat(pending.map(serial => "e" + serial), state.running ? ["h"] : []);
            if (choices.length === 0) {
              orders++;
              const done = state.trace.filter(event => event.startsWith("do"));
              if (requests[2].exclusive ? done.includes("do3") : done.filter(event => event === "do3").length !== 1 || done[done.length - 1] !== "do3")
                broken.push(path.join(" ") + ": " + state.trace.join(" "));
              return;
            }
            for (const name of choices) {
              const next = step(state, requests, name), serial = Number(name[1]);
              const newest = name[0] === "a" ? serial : asked;
              for (const event of next.trace.slice(state.trace.length))
                if (event.startsWith("do") && (next.running || event !== "do" + newest) || event.startsWith("hook") && state.running && name !== "h")
                  broken.push(path.concat(name).join(" ") + ": " + next.trace.join(" "));
              explore(next, requests, newest, name[0] === "a" ? pending.concat(serial) : pending.filter(other => name !== "e" + other), path.concat(name));
            }
          };
          for (const first of kinds)
            for (const second of kinds)
              for (const third of kinds)
                explore(start, [first, second, third], 0, [], []);
          sequence.equal("in every order only the newest request is carried out, once, and never beside a hook", [orders > 1000, broken.length, broken.slice(0, 3)], [true, 0, []]);
        }
      },
      {
        name: "terminal outcomes",
        run: () => {
          root.launch("ok", ["sh", "-c", "exit 0"]);
          root.launch("code", ["sh", "-c", "exit 4"]);
          root.launch("missing", ["/nonexistent/hook"]);
          root.launch("dropped", ["sh", "-c", "sleep 0.2"]).destroy();
        },
        until: () => root.outcomes.ok && root.outcomes.code && root.outcomes.missing,
        then: () => sequence.shell("sleep 0.6", () => root.waited = true)
      },
      {
        name: "late events",
        until: () => root.waited,
        then: () => sequence.equal("one outcome per run, none after destruction", [root.outcomes.ok, root.outcomes.code, root.outcomes.missing, root.outcomes.dropped === undefined],
                                   [["succeeded"], ["failed"], ["failed-to-start"], true])
      }
    ]
  }
}
'''


if __name__ == '__main__':
    source = arguments(__doc__)
    finish([run_case('hook-service', source, FILES, STUBS, SERVICE),
            run_case('hook-wallpaper', source, FILES, STUBS, WALLPAPER),
            run_case('hook-invocation', source, FILES, STUBS, INVOCATION)])
