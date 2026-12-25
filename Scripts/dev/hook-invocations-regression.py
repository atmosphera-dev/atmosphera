#!/usr/bin/env python3
"""Overlapping handler and session hook runs, with real children, in the VM."""
from session_ownership_support import arguments, finish, run_case


FILES = ('Services/Control/HooksService.qml', 'Services/Control/HookInvocation.qml', 'Helpers/HookCompletion.js')
STUBS = {
    'Commons/Settings.qml': '''pragma Singleton
import QtQuick
QtObject {
  property QtObject data: QtObject {
    property var hooks: ({})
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
    'Services/Theming/TemplateProcessor.qml': 'pragma Singleton\nimport QtQuick\nQtObject { signal colorsGenerated }\n',
    'Services/UI/WallpaperService.qml': 'pragma Singleton\nimport QtQuick\n'
        'QtObject { signal wallpaperChanged(string screenName, string path) }\n',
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
  readonly property string work: Quickshell.env("CASE_WORK")
  property var events: []
  property string log: ""
  property bool read: false

  function note(event) { events = events.concat([event]); }
  function seen(event) { return events.indexOf(event) !== -1; }
  // A child that ends with the given code once its own barrier is released.
  function held(name, code) { return `echo ${name}-ready >> ${work}/log; read go < ${work}/${name}; exit ${code}`; }
  function release(name) { sequence.shell(`echo go > ${work}/${name}`); }
  function configure(handlers, session, listeners) {
    Settings.data.hooks = {enabled: true, handlers: handlers, session: session || "", listeners: listeners || {}};
  }
  function readLog(done) {
    read = false;
    sequence.shell(`cat ${work}/log 2>/dev/null`, text => { log = text; read = true; if (done) done(); });
  }
  // One barrier per held child, and a session hook that waits at the one named by its action.
  function prepare() {
    read = false;
    sequence.shell(`cd ${work} && mkfifo a b c shutdown reboot && printf '%s\n' 'read go < ${work}/$1' > session.sh`, () => read = true);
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
        name: "overlapping session hooks",
        run: () => {
          root.events = [];
          root.configure({}, `sh ${root.work}/session.sh`);
          HooksService.executeSessionHook("shutdown", () => root.note("shutdown"));
          HooksService.executeSessionHook("reboot", () => root.note("reboot"));
          root.release("reboot");
        },
        until: () => root.seen("reboot"),
        then: () => { sequence.equal("a power action waits for its own hook", root.events, ["reboot"]); root.release("shutdown"); }
      },
      {
        name: "second session hook",
        until: () => root.seen("shutdown"),
        then: () => sequence.equal("each power action runs once", root.events, ["reboot", "shutdown"])
      },
      {
        name: "handler that ends during another's session hook",
        run: () => {
          root.events = [];
          root.configure({rebootAction: {command: "exit 0"}, screenOffAction: {command: "exit 0"}}, `sh ${root.work}/session.sh`);
          HooksService.runHandler("rebootAction", () => HooksService.executeSessionHook("reboot", () => root.note("reboot")));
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
          root.configure({suspendAction: {command: `trap 'echo stopped >> ${root.work}/stop; exit 0' TERM; while :; do sleep 0.1; done`},
                          hibernateAction: {command: root.held("c", 0)}});
          HooksService.runHandler("suspendAction", () => sequence.shell(`echo continued >> ${root.work}/stop`, () => root.note("suspend")));
          root.read = false;
        },
        until: () => root.seen("suspend"),
        then: () => sequence.shell(`cat ${root.work}/stop`, text => { root.log = text; root.read = true; })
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
          root.configure({suspendAction: {command: `echo $$ > ${root.work}/pid; trap '' TERM; while :; do sleep 0.1; done`}});
          HooksService.runHandler("suspendAction", () => sequence.shell(`kill -0 $(cat ${root.work}/pid) 2>/dev/null && echo alive || echo gone`,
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
          root.configure({suspendAction: {command: "while :; do sleep 0.1; done"}}, `read go < ${root.work}/shutdown; echo finished >> ${root.work}/session-end #`);
          HooksService.executeSessionHook("shutdown", () => {
            root.note("shutdown");
            sequence.shell(`cat ${root.work}/session-end`, text => { root.log = text; root.read = true; });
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
          root.configure({}, `trap 'echo stopped >> ${root.work}/session-stop; exit 0' TERM; while :; do sleep 0.1; done #`);
          HooksService.executeSessionHook("shutdown", () => {
            root.note("shutdown");
            sequence.shell(`echo continued >> ${root.work}/session-stop; cat ${root.work}/session-stop`, text => { root.log = text; root.read = true; });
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
    sequence.shell(`for i in $(seq 300); do grep -qx '${line}' ${work}/wallpaper 2>/dev/null && break; sleep 0.05; done; sleep 0.5; cat ${work}/wallpaper`,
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
        name: "wallpaper colors turned off during two session hooks",
        run: () => {
          root.configure({}, `sh ${root.work}/session.sh`, {wallpaperChange: `echo $1 $2 >> ${root.work}/wallpaper`,
                                                            colorGeneration: `echo colors >> ${root.work}/wallpaper`});
          Settings.data.colorSchemes.monitorForColors = "TEST";
          Settings.data.colorSchemes.useWallpaperColors = true;
          HooksService.executeSessionHook("shutdown", () => root.note("shutdown"));
          HooksService.executeSessionHook("reboot", () => root.note("reboot"));
          WallpaperService.wallpaperChanged("TEST", "/fixture.png");
          sequence.check("the wallpaper hook waits for its colors", HooksService.pendingWallpaperHook !== null);
          Settings.data.colorSchemes.useWallpaperColors = false;
          root.readHookOutput("/fixture.png TEST");
        },
        until: () => root.read,
        then: () => sequence.equal("the wallpaper hook runs, both power actions still wait", [root.log, root.events], ["/fixture.png TEST\n", []])
      },
      {
        name: "reboot after the released wallpaper hook",
        run: () => root.release("reboot"),
        until: () => root.seen("reboot"),
        then: () => sequence.equal("only the settled hook's action runs", root.events, ["reboot"])
      },
      {
        name: "shutdown after the released wallpaper hook",
        run: () => root.release("shutdown"),
        until: () => root.seen("shutdown"),
        then: () => sequence.equal("the other action follows its own hook", root.events, ["reboot", "shutdown"])
      },
      {
        name: "later colors",
        run: () => { TemplateProcessor.colorsGenerated(); root.readHookOutput("colors"); },
        until: () => root.read,
        then: () => sequence.equal("later colors repeat neither the wallpaper hook nor an action", [root.log, root.events],
                                   ["/fixture.png TEST\ncolors\n", ["reboot", "shutdown"]])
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
