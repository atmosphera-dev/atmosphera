// Private shell for compositor-publication-units.py. Never imported by the
// production shell. Drives the real CompositorService facade from a scripted
// backend in both notification orders and records what every facade
// notification callback can read at that moment.
import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Compositor

ShellRoot {
  id: root
  property var records: []
  property var publications: []
  property string step: ""
  readonly property string boundTitle: CompositorService.getFocusedWindowTitle()

  QtObject {
    id: fake
    property ListModel workspaces: ListModel {}
    property var windows: []
    property var focusedWindowId: null
    signal workspaceChanged
    signal activeWindowChanged
    signal windowListChanged
    function initialize() {
    }
  }

  QtObject {
    id: niri
    property var workspaces: ({
                                count: 0,
                                get: () => null
                              })
    property var windows: []
    property var focusedWindowId: null
    property var focusedWorkspaceId: null
    property bool overviewActive: false
    property bool ready: false
    property var outputSnapshot: ({
                                    available: false,
                                    outputs: {}
                                  })
    signal statePublished
    signal displayScalesChanged
    signal workspaceChanged
    signal activeWindowChanged
    signal windowListChanged
  }

  // Real backends whose windows are acted on through their Wayland toplevel.
  ExtWorkspaceService {
    id: genericBackend
  }
  LabwcService {
    id: labwcBackend
  }
  property var toplevelCalls: []
  Component {
    id: toplevelComponent
    QtObject {
      property string label: ""
      function activate() {
        root.toplevelCalls = root.toplevelCalls.concat(["focus " + label]);
      }
      function close() {
        root.toplevelCalls = root.toplevelCalls.concat(["close " + label]);
      }
    }
  }

  // A grouped icon holds the row it was given. Acting on it must reach the
  // window that has that id now, and nothing once that window has closed.
  function groupedActionCase(name, service) {
    const row = (id, label) => ({
      id: id,
      title: label,
      appId: "fixture.same",
      output: "",
      workspaceId: "7",
      toplevel: toplevelComponent.createObject(root, {
                                                 label: label
                                               })
    });
    toplevelCalls = [];
    service.windows = [row(101, "one"), row(102, "two")];
    CompositorService.backend = service;
    CompositorService.setupBackendConnections();
    const group = CompositorService.getWindowsForWorkspace("7");
    CompositorService.focusWindow(group[1]);
    CompositorService.closeWindow(group[0]);
    const live = toplevelCalls;
    service.windows = [row(101, "one"), row(103, "three")];
    service.windowListChanged();
    CompositorService.focusWindow(group[1]);
    CompositorService.closeWindow(group[1]);
    CompositorService.focusWindow(null);
    const passed = group.length === 2 && JSON.stringify(live) === JSON.stringify(["focus two", "close one"]) && toplevelCalls.length === 2;
    return {
      name: name,
      passed: passed,
      settled: passed,
      records: [],
      calls: toplevelCalls
    };
  }

  function view(signalName) {
    const focused = CompositorService.getFocusedWindow();
    const rows = [];
    for (let i = 0; i < CompositorService.windows.count; i++) {
      const row = CompositorService.windows.get(i);
      rows.push({
                  id: row.id,
                  title: row.title,
                  isFocused: row.isFocused
                });
    }
    const id = CompositorService.focusedWindowId === undefined ? "absent" : CompositorService.focusedWindowId;
    const index = CompositorService.focusedWindowIndex;
    const atIndex = index >= 0 && index < rows.length ? rows[index] : null;
    const title = CompositorService.getFocusedWindowTitle();
    const flagged = rows.filter(row => row.isFocused).map(row => row.id);
    const expected = atIndex ? atIndex.id : null;
    const checks = {
      index_names_id: id === "absent" || id === expected,
      getter: (focused ? focused.id : null) === expected,
      getter_title: !focused || focused.title === title,
      title: title === (atIndex ? atIndex.title : ""),
      // A consumer binding is current once the facade signals; inside a
      // property-change handler other bindings may still be pending.
      bound_title: (signalName !== "windowListChanged" && signalName !== "activeWindowChanged") || boundTitle === title,
      one_flagged_row: JSON.stringify(flagged) === JSON.stringify(expected === null ? [] : [expected])
    };
    return {
      step: step,
      signal: signalName,
      focusedWindowId: id,
      focusedWindowIndex: index,
      focused: focused ? focused.id : null,
      title: title,
      boundTitle: boundTitle,
      rows: rows,
      checks: checks,
      coherent: Object.keys(checks).every(key => checks[key])
    };
  }
  function record(signalName) {
    records.push(view(signalName));
  }
  onBoundTitleChanged: record("boundTitle")

  Connections {
    target: CompositorService
    ignoreUnknownSignals: true
    function onSnapshotChanged() {
      const s = CompositorService.snapshot;
      const current = CompositorService.getCurrentWorkspace();
      root.publications.push({
                               snapshot: s,
                               coherent: s.focusedWindowId === CompositorService.focusedWindowId && s.focusedWorkspaceId === (current?.id ?? null) && s.windows.length === CompositorService.windows.count && s.workspaces.length === CompositorService.workspaces.count && s.overviewActive === CompositorService.overviewActive
                             });
    }
    function onWindowListChanged() {
      root.record("windowListChanged");
    }
    function onActiveWindowChanged() {
      root.record("activeWindowChanged");
    }
    function onFocusedWindowIdChanged() {
      root.record("focusedWindowIdChanged");
    }
    function onFocusedWindowIndexChanged() {
      root.record("focusedWindowIndexChanged");
    }
  }

  function w(id, title) {
    return {
      id: id,
      title: title || ("Window " + id),
      appId: "fixture." + id,
      workspaceId: 1
    };
  }

  // windows: null keeps the current array (no list change). order: which
  // backend notifications follow the state change, in that order.
  readonly property var steps: [
    {
      name: "open-a-list-first",
      windows: [w(1)],
      focused: 1,
      order: ["list", "active"]
    },
    {
      name: "open-b-list-first",
      windows: [w(1), w(2)],
      focused: 2,
      order: ["list", "active"]
    },
    {
      name: "open-c-active-first",
      windows: [w(1), w(2), w(3)],
      focused: 3,
      order: ["active", "list"]
    },
    {
      name: "focus-a-only",
      windows: null,
      focused: 1,
      order: ["active"]
    },
    {
      name: "focus-before-membership",
      windows: null,
      focused: 4,
      order: ["active"]
    },
    {
      name: "membership-after-focus",
      windows: [w(1), w(2), w(3), w(4)],
      focused: 4,
      order: ["list"]
    },
    {
      name: "list-with-stale-focus-then-focus",
      windows: [w(1), w(2), w(3), w(4), w(5)],
      focused: 4,
      order: ["list"]
    },
    {
      name: "focus-new-e",
      windows: null,
      focused: 5,
      order: ["active"]
    },
    {
      name: "same-id-title-change",
      windows: [w(1), w(2), w(3), w(4), w(5, "Renamed 5")],
      focused: 5,
      order: ["list", "active"]
    },
    {
      name: "reorder-focused-moves",
      windows: [w(5, "Renamed 5"), w(1), w(2), w(3), w(4)],
      focused: 5,
      order: ["list"]
    },
    {
      name: "close-unfocused-b",
      windows: [w(5, "Renamed 5"), w(1), w(3), w(4)],
      focused: 5,
      order: ["list"]
    },
    {
      name: "close-focused-e-active-first",
      windows: [w(1), w(3), w(4)],
      focused: 3,
      order: ["active", "list"]
    },
    {
      name: "close-focused-c-list-first",
      windows: [w(1), w(4)],
      focused: 1,
      order: ["list", "active"]
    },
    {
      name: "focus-none",
      windows: null,
      focused: null,
      order: ["active"]
    },
    {
      name: "focus-returns",
      windows: null,
      focused: 4,
      order: ["active"]
    },
    {
      name: "empty",
      windows: [],
      focused: null,
      order: ["list", "active"]
    }
  ]

  // A case that throws has failed; the others still run and get reported.
  function attempt(name, test) {
    try {
      return test();
    } catch (error) {
      return {
        name: name,
        passed: false,
        settled: false,
        records: [],
        error: String(error)
      };
    }
  }

  function run() {
    const results = [["generic", genericBackend], ["labwc", labwcBackend]].map(([label, service]) => {
      const name = "grouped rows act on their window, " + label;
      return attempt(name, () => groupedActionCase(name, service));
    });
    CompositorService.backend = fake;
    CompositorService.setupBackendConnections();
    for (const s of steps) {
      step = s.name;
      records = [];
      if (s.windows !== null)
        fake.windows = s.windows;
      fake.focusedWindowId = s.focused;
      for (const kind of s.order) {
        if (kind === "list")
          fake.windowListChanged();
        else
          fake.activeWindowChanged();
      }
      const final = view("final");
      const member = fake.windows.some(row => row.id === s.focused);
      const expectedFocus = member ? s.focused : null;
      const settled = final.coherent && (final.focusedWindowId === "absent" ? final.focused === expectedFocus : final.focusedWindowId === expectedFocus);
      results.push({
                     name: s.name,
                     order: s.order,
                     records: records.slice(),
                     final: final,
                     expectedFocus: expectedFocus,
                     settled: settled,
                     notified: records.some(r => r.signal === "windowListChanged" || r.signal === "activeWindowChanged"),
                     passed: settled && records.every(r => r.coherent)
                   });
    }
    results.push(snapshotCase(), attempt("late state file", earlyScalesCase), attempt("followed outputs", followedScalesCase), attempt("unknown display", unknownDisplayCase));
    console.info("PUBLICATION_RESULT|" + JSON.stringify(results));
    Qt.exit(0);
  }

  function snapshotCase() {
    CompositorService.backend = niri;
    CompositorService.setupBackendConnections();
    publications = [];
    const unseen = CompositorService["snapshot"];
    niri.ready = true;
    niri.statePublished();
    const empty = CompositorService["snapshot"];
    const workspace = {
      id: "0",
      idx: 1,
      isFocused: true
    };
    niri.workspaces = {
      count: 1,
      get: () => workspace
    };
    niri.focusedWorkspaceId = workspace.id;
    niri.focusedWindowId = "9007199254740993";
    niri.windows = [w("9007199254740992"), w(niri.focusedWindowId)];
    niri.statePublished();
    const full = CompositorService["snapshot"];
    niri.statePublished();
    niri.overviewActive = true;
    niri.statePublished();
    const opened = CompositorService["snapshot"];
    niri.overviewActive = false;
    niri.statePublished();
    const closed = CompositorService["snapshot"];
    niri.ready = false;
    niri.focusedWorkspaceId = null;
    niri.focusedWindowId = null;
    niri.workspaces = {
      count: 0,
      get: () => null
    };
    niri.windows = [];
    niri.statePublished();
    const reset = CompositorService["snapshot"];
    const overviewPublished = unseen.overviewActive === false && full.overviewActive === false && opened.overviewActive === true && closed.overviewActive === false && reset.overviewActive === false && opened.revision === full.revision + 1 && closed.revision === opened.revision + 1;
    const passed = unseen?.ready === false && empty?.ready === true && empty.workspaces.length === 0 && empty.windows.length === 0 && full?.ready === true && full.focusedWorkspaceId === "0" && full.workspaces[0].id === "0" && full.focusedWindowId === "9007199254740993" && full.windows[0].id === "9007199254740992" && full.windows[1].isFocused && reset?.ready
          === false && reset.workspaces.length === 0 && reset.windows.length === 0 && reset.focusedWindowId === null && reset.focusedWorkspaceId === null && empty.revision === unseen.revision + 1 && full.revision === empty.revision + 1 && reset.revision === closed.revision + 1 && publications.length === 5 && publications.every(p => p.coherent)
          && overviewPublished;
    return {
      name: "coherent replace-only snapshots, including ready-empty, overview and disconnect",
      passed: passed,
      settled: passed,
      records: publications.map(p => ({
        signal: "snapshotChanged",
        coherent: p.coherent
      })),
    publications: publications
  };
  }

    function scales(name, scale) {
    const records = {};
    records[name] = {
    name: name,
    scale: scale
  };
    return records;
  }
    function verdict(name, checks) {
    const failed = checks.filter(check => JSON.stringify(check[1]) !== JSON.stringify(check[2]));
    return {
    name: name,
    passed: failed.length === 0,
    settled: failed.length === 0,
    records: [],
    failed: failed
  };
  }

    // The state file is read late. Its older scales must not replace reported
    // ones, and nothing may be saved over it before it has been read.
    function earlyScalesCase() {
    const checks = [];
    ShellState.isLoaded = false;
    ShellState.data.display = scales("A", 1);
    ShellState.isLoaded = true;
    checks.push(["saved scale stands in until one is reported", CompositorService.getDisplayScale("A"), 1]);
    ShellState.isLoaded = false;
    CompositorService.onDisplayScalesUpdated(scales("A", 1.5));
    CompositorService.onDisplayScalesUpdated(scales("A", 2));
    checks.push(["not saved before loading", ShellState.getDisplay().A.scale, 1]);
    ShellState.data.launcherUsage = {
    kept: 3
  };
    ShellState.isLoaded = true;
    checks.push(["reported scale stays", CompositorService.getDisplayScale("A"), 2]);
    checks.push(["saved after loading", ShellState.getDisplay().A?.scale, 2]);
    checks.push(["other state stays", ShellState.getLauncherUsageCount("kept"), 3]);
    return verdict("reported scales outlive a late state file", checks);
  }

    function publishOutputs(available, outputs) {
    niri.outputSnapshot = {
    available: available,
    outputs: outputs
  };
    niri.displayScalesChanged();
  }
    function followedScalesCase() {
    const checks = [];
    let saves = 0;
    const count = () => saves++;
    ShellState.displayStateChanged.connect(count);
    niri.outputSnapshot = {
    available: true,
    outputs: scales("B", 1.5)
  };
    CompositorService.backend = niri;
    CompositorService.setupBackendConnections();
    checks.push(["present outputs", CompositorService.getDisplayScale("B"), 1.5]);
    publishOutputs(true, scales("B", 1.25));
    checks.push(["changed scale", CompositorService.getDisplayScale("B"), 1.25]);
    const saved = saves;
    publishOutputs(true, scales("B", 1.25));
    checks.push(["same scales are not saved again", saves, saved]);
    publishOutputs(false, {});
    checks.push(["last scales stay while niri is away", CompositorService.displayScales, scales("B", 1.25)]);
    checks.push(["and stay saved", ShellState.getDisplay().B?.scale, 1.25]);
    publishOutputs(true, scales("C", 2));
    checks.push(["the next niri replaces them all", CompositorService.displayScales, scales("C", 2)]);
    checks.push(["also in the saved state", Object.keys(ShellState.getDisplay()), ["C"]]);
    CompositorService.backend = fake;
    publishOutputs(true, scales("D", 3));
    checks.push(["a replaced backend is ignored", CompositorService.displayScales, scales("C", 2)]);
    ShellState.displayStateChanged.disconnect(count);
    return verdict("niri outputs are followed, and kept while it is away", checks);
  }
    function unknownDisplayCase() {
    return verdict("an unknown display has no record", ["constructor", "", null].map(name => [String(name), [CompositorService.getDisplayInfo(name) === null, CompositorService.getDisplayScale(name)], [true, 1]]));
  }

    Component.onCompleted: Qt.callLater(run)
  }
