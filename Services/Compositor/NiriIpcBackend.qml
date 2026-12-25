import Niri 1.0
import QtQuick
import Quickshell
import "../../Helpers/DisplayRecords.js" as DisplayRecords
import "../../Helpers/NiriEdgeNavigation.js" as EdgeNavigation
import "../../Helpers/NiriOutputs.js" as NiriOutputs
import "../../Helpers/NiriReply.js" as NiriReply
import "../../Helpers/NiriRowMove.js" as NiriRowMove
import "../../Helpers/NiriStateApi.js" as NiriStateApi
import qs.Commons
import qs.Services.Keyboard

Item {
  id: root

  readonly property bool stateApiAvailable: _stateApiAvailable
  property bool _stateApiAvailable: false
  property bool ready: false
  readonly property real floatingWindowPosition: Number.MAX_SAFE_INTEGER

  // Keep the existing count/get backend contract without ListModel's
  // conversion of null optional roles to undefined or a type default.
  readonly property var workspaces: ({
                                       count: _workspaceRows.length,
                                       get: index => root._workspaceRows[index]
                                     })
  property var _workspaceRows: []
  property var windows: []
  property var focusedWindowId: null
  property var focusedWorkspaceId: null
  property bool overviewActive: false
  property var keyboardLayouts: []
  property int keyboardLayoutIndex: -1

  signal workspaceChanged
  signal activeWindowChanged
  signal windowListChanged
  signal statePublished

  // The connected niri's outputs, replaced as one value on every change.
  // Unavailable until it has answered, and again once it is gone.
  property var outputSnapshot: ({
                                  available: false,
                                  outputs: {}
                                })
  readonly property var outputCache: outputSnapshot.outputs
  // Screens whose changes say that niri's outputs changed.
  property var observedScreens: Array.from(Quickshell.screens)
  property var workspaceCache: ({})
  property var _pendingReplies: new Map()
  property var _pendingOutputs: new Map()
  readonly property var _outputReader: NiriOutputs.createReader({
                                                                  available: () => root.stateApiAvailable && NiriConnection.isConnected,
                                                                  send: () => NiriRequests.outputs(),
                                                                  observe: (reply, done) => NiriReply.observe(root._pendingOutputs, reply, done),
                                                                  cancel: () => NiriReply.cancel(root._pendingOutputs),
                                                                  schedule: retry => {
                                                                    outputRead.interval = retry ? 250 : 0;
                                                                    outputRead.restart();
                                                                  },
                                                                  unschedule: () => outputRead.stop(),
                                                                  accept: outputs => root.applyOutputs(outputs),
                                                                  failed: message => Logger.w("NiriIpcBackend", "Outputs query failed:", message)
                                                                })
  property int _peerGeneration: 0
  property bool _edgeNavigationBusy: false
  property bool _rowMoveBusy: false

  Timer {
    id: outputRead
    onTriggered: root._outputReader.start()
  }

  Timer {
    id: rowMoveRefresh
    interval: 32
    property var retry: null
    onTriggered: {
      const next = retry;
      retry = null;
      if (next)
        next();
    }
  }

  function scrollingOrdinals(value) {
    if (value == null || value.length !== 2)
      return [];
    const result = Array.from(value, ordinal => Number(ordinal));
    return result.every(ordinal => Number.isSafeInteger(ordinal) && ordinal > 0) ? result : [];
  }

  function extractWindow(win) {
    const layout = win.layout ?? {};
    const tilePosition = Array.from(layout.tilePosInWorkspaceView ?? []);
    return {
      id: win.id,
      title: win.title ?? "",
      appId: win.appId ?? "",
      workspaceId: win.workspaceId ?? null,
      isFloating: !!win.isFloating,
      isUrgent: !!win.isUrgent,
      pid: win.pid ?? null,
      output: "",
      position: win.isFloating ? {
                                   x: floatingWindowPosition,
                                   y: floatingWindowPosition
                                 } : {
        x: tilePosition[0] ?? 0,
        y: tilePosition[1] ?? 0
      },
      layout: {
        posInScrollingLayout: scrollingOrdinals(layout.posInScrollingLayout),
        tileSize: Array.from(layout.tileSize ?? []),
        windowSize: Array.from(layout.windowSize ?? []),
        tilePosInWorkspaceView: tilePosition,
        windowOffsetInTile: Array.from(layout.windowOffsetInTile ?? [])
      }
    };
  }

  function extractWorkspace(ws) {
    return {
      id: ws.id,
      idx: ws.idx,
      name: ws.name ?? "",
      output: ws.output ?? "",
      isFocused: !!ws.isFocused,
      isActive: !!ws.isActive,
      isUrgent: !!ws.isUrgent,
      activeWindowId: ws.activeWindowId ?? null,
      isOccupied: false
    };
  }

  function getWindowOutput(win) {
    return (workspaceCache[win.workspaceId]?.output ?? "") || null;
  }

  function toSortedWindowList(windowList) {
    return Array.from(windowList, win => {
      const ws = workspaceCache[win.workspaceId];
      const output = ws ? outputCache[ws.output] : null;
      return {
        win,
        idx: ws?.idx ?? 0,
        x: output?.x ?? 0,
        y: output?.y ?? 0
      };
    }).sort((a, b) => {
      const order = a.x - b.x || a.y - b.y || a.idx - b.idx || a.win.position.x - b.win.position.x || a.win.position.y - b.win.position.y;
      if (order)
        return order;
      const left = a.win.id;
      const right = b.win.id;
      return left.length - right.length || (left === right ? 0 : left < right ? -1 : 1);
    }).map(info => info.win);
  }

  function publishState() {
    const streamReady = stateApiAvailable && NiriConnection.isConnected && NiriState.initialStateReceived;
    const nextWindows = streamReady ? Array.from(NiriState.windowsSnapshot(), root.extractWindow) : [];
    const nextWorkspaces = streamReady ? Array.from(NiriState.workspacesSnapshot(), root.extractWorkspace) : [];
    const occupied = new Set(nextWindows.map(win => win.workspaceId));
    const cache = ({});
    for (const ws of nextWorkspaces) {
      ws.isOccupied = ws.activeWindowId !== null || occupied.has(ws.id);
      cache[ws.id] = ws;
    }
    for (const win of nextWindows)
      win.output = cache[win.workspaceId]?.output ?? "";

    const workspacesChanged = JSON.stringify(_workspaceRows) !== JSON.stringify(nextWorkspaces);
    if (workspacesChanged) {
      workspaceCache = cache;
      _workspaceRows = nextWorkspaces;
    }
    const sorted = toSortedWindowList(nextWindows);
    const windowsChanged = JSON.stringify(windows) !== JSON.stringify(sorted);
    const nextFocus = streamReady ? NiriState.focusedWindowId ?? null : null;
    const focusChanged = focusedWindowId !== nextFocus;
    const nextWorkspaceFocus = streamReady ? NiriState.focusedWorkspaceId ?? null : null;
    const nextOverview = streamReady && NiriState.overviewOpen;
    const publicationChanged = workspacesChanged || windowsChanged || focusChanged || focusedWorkspaceId !== nextWorkspaceFocus || overviewActive !== nextOverview || ready !== streamReady;
    if (windowsChanged)
      windows = sorted;
    focusedWindowId = nextFocus;
    focusedWorkspaceId = nextWorkspaceFocus;
    overviewActive = nextOverview;
    updateKeyboardLayouts(streamReady ? NiriState.keyboardLayouts : null);
    ready = streamReady;

    if (publicationChanged)
      statePublished();
    if (workspacesChanged)
      workspaceChanged();
    if (windowsChanged)
      windowListChanged();
    if (focusChanged)
      activeWindowChanged();
  }

  function updateKeyboardLayouts(layouts) {
    const names = Array.from(layouts?.names ?? [], String);
    const index = layouts?.currentIdx ?? -1;
    if (index === keyboardLayoutIndex && JSON.stringify(keyboardLayouts) === JSON.stringify(names))
      return;
    keyboardLayouts = names;
    keyboardLayoutIndex = index;
    KeyboardLayoutService.setCurrentLayout(names[index] ?? "", names[0] ?? "");
  }

  function applyOutputs(outputs) {
    if (outputSnapshot.available && DisplayRecords.same(outputs, outputCache))
      return;
    outputSnapshot = {
      available: true,
      outputs
    };
    publishState();
  }

  function bootstrap() {
    _outputReader.refresh();
  }

  // Another niri answers from here on; the last one's outputs say nothing
  // about it.
  function restartOutputs() {
    _outputReader.retire();
    if (outputSnapshot.available)
      outputSnapshot = {
        available: false,
        outputs: {}
      };
    publishState();
    bootstrap();
  }

  function initialize() {
    bootstrap();
  }
  function safeUpdateOutputs() {
    bootstrap();
  }
  function safeUpdateWorkspaces() {
    publishState();
  }
  function safeUpdateWindows() {
    publishState();
  }

  function queryDisplayScales() {
    bootstrap();
  }

  Connections {
    target: root.stateApiAvailable ? NiriState : null
    function onStateChanged() {
      root.publishState();
    }
  }

  Connections {
    target: root.stateApiAvailable ? NiriConnection : null
    function onConnectedChanged() {
      root._peerGeneration++;
      root.restartOutputs();
    }
    function onSocketPathChanged() {
      root.restartOutputs();
    }
    function onEndpointSourceChanged() {
      root.restartOutputs();
    }
  }

  // niri has no event for its outputs. It updates them before it tells Wayland
  // clients, so a read that follows one of these always sees the change.
  Connections {
    target: root.stateApiAvailable ? NiriEvents : null
    function onConfigLoaded(failed) {
      root.bootstrap();
    }
  }
  onObservedScreensChanged: {
    // Also runs while this object is still being set up
    if (stateApiAvailable)
      bootstrap();
  }
  Variants {
    model: root.observedScreens
    Connections {
      required property var modelData
      target: modelData
      function onGeometryChanged() {
        root.bootstrap();
      }
      function onPhysicalPixelDensityChanged() {
        root.bootstrap();
      }
      function onLogicalPixelDensityChanged() {
        root.bootstrap();
      }
      function onOrientationChanged() {
        root.bootstrap();
      }
    }
  }

  Component.onCompleted: {
    _stateApiAvailable = NiriStateApi.hasStateApi(typeof NiriState === "undefined" ? null : NiriState);
    publishState();
    bootstrap();
  }
  Component.onDestruction: {
    _outputReader.retire();
    NiriReply.cancel(_pendingReplies);
  }

  // An operation that derives actions from stream state keeps one guard for
  // every step, even if a request socket survives an event-stream reconnect.
  function currentStateGuard() {
    const generation = _peerGeneration;
    return () => root.ready && NiriConnection.isConnected && generation === root._peerGeneration;
  }

  function request(name, send, completed, current) {
    function fail(message) {
      Logger.w("NiriIpcBackend", name + " failed:", message);
      if (completed)
        completed(false, message);
    }
    if (!stateApiAvailable || (current && !current())) {
      fail("IPC unavailable");
      return;
    }
    let reply;
    try {
      reply = send();
    } catch (error) {
      fail(String(error));
      return;
    }
    if (!NiriReply.observe(_pendingReplies, reply, result => {
      if (current && !current())
        fail("IPC state retired");
      else if (result.isError)
        fail(result.error.message);
      else if (completed)
        completed(true, "", result.value);
    }))
      fail("IPC returned no reply");
  }

  function handleStateAction(name, send, completed) {
    request(name, send, completed, currentStateGuard());
  }

  function workspaceForId(id) {
    return ready && typeof id === "string" ? _workspaceRows.find(row => row.id === id) ?? null : null;
  }

  function windowForId(id) {
    return ready && typeof id === "string" ? windows.find(row => row.id === id) ?? null : null;
  }

  function switchToWorkspace(workspace) {
    if (workspaceForId(workspace?.id))
      handleStateAction("switchToWorkspace", () => NiriActions.focusWorkspace({
                                                                                Id: workspace.id
                                                                              }));
  }
  function scrollWorkspaceContent(direction) {
    handleStateAction("scrollWorkspaceContent", () => NiriActions.sendAction(direction < 0 ? {
                                                                                               FocusColumnLeft: {}
                                                                                             } : {
                                                                               FocusColumnRight: {}
                                                                             }));
  }
  function focusWindow(win) {
    if (windowForId(win?.id))
      handleStateAction("focusWindow", () => NiriActions.focusWindow(win.id));
  }
  function closeWindow(win) {
    if (windowForId(win?.id))
      handleStateAction("closeWindow", () => NiriActions.closeWindow(win.id));
  }

  function transferWindow(windowId, workspaceId, completed, current) {
    root.request("moveWindowToWorkspace", () => NiriActions.moveWindowToWorkspace(windowId, {
                                                                                    Id: workspaceId
                                                                                  }, false), completed, current);
  }

  function queryMoveWindows(windowId, completed, current) {
    root.request("Confirm window move", () => NiriRequests.windows(), (ok, error, rows) => {
      const windows = ok ? Array.from(rows) : [];
      completed(ok, error, windows.find(win => win.id === windowId), windows);
    }, current);
  }

  // An insert moves into a live empty workspace first. Never reorder on a
  // rejected move, across stream generations, or on an unconfirmed move.
  function moveWindowToWorkspace(windowId, workspaceId, completed, insertAtIndex) {
    const done = typeof completed === "function" ? completed : () => {};
    const window = windowForId(windowId);
    const workspace = workspaceForId(workspaceId);
    const insert = insertAtIndex != null;
    if (!window || !workspace || window.workspaceId === workspaceId || (insert && (workspace.isOccupied || !Number.isSafeInteger(insertAtIndex) || insertAtIndex < 1))) {
      done(false, "Invalid or stale move target");
      return;
    }
    const reference = {
      Id: workspaceId
    };
    const current = currentStateGuard();
    transferWindow(windowId, workspaceId, (ok, error) => {
      if (!ok || !insert) {
        done(ok, error);
        return;
      }
      root.queryMoveWindows(windowId, (ok, error, win) => {
        if (!ok) {
          done(false, error);
          return;
        }
        if (!root.workspaceForId(workspaceId) || win?.workspaceId !== workspaceId) {
          done(false, "Window did not reach the target workspace");
          return;
        }
        root.request("moveWorkspaceToIndex", () => NiriActions.moveWorkspaceToIndex(String(insertAtIndex), reference), done, current);
      }, current);
    }, current);
  }

  // Request/reply sockets and the event stream are independent. Read the
  // compositor's actual window state after each action rather than treating
  // Handled as a layout change. Never retry an action, even on transport error.
  function moveWindowWithinWorkspace(windowId, target, completed) {
    movePositionedWindow(windowId, target, completed, false);
  }

  // A positioned move ends with the window active in the destination workspace.
  // observed.focused is false if a layer surface holds keyboard focus. A drop
  // back at the origin is a no-op and does not change selection or focus.
  function moveWindowToPosition(windowId, target, completed) {
    movePositionedWindow(windowId, target, completed, true);
  }

  function movePositionedWindow(windowId, target, completed, allowTransfer) {
    const done = typeof completed === "function" ? completed : () => {};
    const workspaceId = target?.workspaceId;
    const current = currentStateGuard();
    const source = windowForId(windowId);
    const sourceId = source?.workspaceId;
    const transfer = sourceId !== workspaceId;
    function observation(win, focusedId) {
      return win ? {
                     workspaceId: win.workspaceId,
                     posInScrollingLayout: win.layout.posInScrollingLayout,
                     focused: win.id === focusedId
                   } : null;
    }
    let observed = current() ? observation(source, root.focusedWindowId) : null;
    if (_rowMoveBusy || !workspaceForId(workspaceId)) {
      done(false, _rowMoveBusy ? "A positioned move is already running" : "Invalid or stale workspace", observed);
      return;
    }
    const intent = {
      kind: target.kind,
      anchorId: target.anchorId,
      index: target.index
    };
    const sourceColumns = NiriRowMove.columnsFor(windows, sourceId);
    const initial = transfer ? NiriRowMove.columnsFor(windows, workspaceId) : sourceColumns;
    const final = NiriRowMove.destination(initial, windowId, intent);
    if (!sourceColumns || !NiriRowMove.locate(sourceColumns, windowId) || !final || (transfer && (!allowTransfer || !workspaceForId(sourceId)))) {
      done(false, "Invalid or stale move target", observed);
      return;
    }
    _rowMoveBusy = true;

    function finish(ok, error) {
      root._rowMoveBusy = false;
      done(ok, error, current() ? observed : null);
    }
    function snapshot(receive) {
      root.queryMoveWindows(windowId, (ok, error, moved, rows) => {
        if (!ok) {
          receive(null, error);
          return;
        }
        const wins = rows.map(root.extractWindow);
        const workspace = moved?.workspaceId;
        const focusedId = rows.find(win => win.isFocused)?.id ?? null;
        observed = observation(moved ? root.extractWindow(moved) : null, focusedId);
        // Relative actions use the selected tile of the active layout workspace.
        // A layer surface can hold keyboard focus even after FocusWindow selects it.
        root.request("Confirm positioned move selection", () => NiriRequests.workspaces(), (ok, error, workspaces) => {
          if (!ok) {
            receive(null, error);
            return;
          }
          const targetWorkspace = Array.from(workspaces).find(ws => ws.id === workspaceId);
          receive({
                    columns: NiriRowMove.columnsFor(wins, workspaceId),
                    sourceColumns: transfer && workspace === sourceId ? NiriRowMove.columnsFor(wins, sourceId) : null,
                    targetExists: !!targetWorkspace,
                    workspace,
                    focusedId,
                    activeId: targetWorkspace?.isFocused ? targetWorkspace.activeWindowId ?? null : null
                  }, "");
        }, current);
      }, current);
    }
    function failAfterAction(error) {
      snapshot(() => finish(false, error));
    }
    function retryObservation(confirm) {
      rowMoveRefresh.retry = confirm;
      rowMoveRefresh.start();
    }
    function transferToTarget() {
      root.transferWindow(windowId, workspaceId, (ok, error) => {
        if (!ok) {
          failAfterAction(error);
          return;
        }
        const deadline = Date.now() + 1000;
        function confirm() {
          snapshot((state, queryError) => {
            if (!state) {
              finish(false, queryError);
            } else if (state.targetExists && state.workspace === workspaceId && NiriRowMove.compatibleArrival(state.columns, windowId, initial)) {
              // Even an already-positioned arrival must select the moved tile.
              advance(state);
            } else if (Date.now() < deadline && matchesBeforeMove(state)) {
              retryObservation(confirm);
            } else {
              finish(false, "Window did not reach an unchanged target workspace");
            }
          });
        }
        confirm();
      }, current);
    }
    function matchesBeforeMove(state) {
      return state.workspace === sourceId && NiriRowMove.sameLayout(state.columns, initial) && (!transfer || (state.targetExists && NiriRowMove.sameLayout(state.sourceColumns, sourceColumns)));
    }
    function focusMatchesMove(state) {
      // No focused toplevel is valid when a layer holds keyboard focus.
      return state.focusedId === null || state.focusedId === windowId;
    }
    function advance(state) {
      const step = NiriRowMove.nextStep(state.columns, state.activeId, windowId, intent, final);
      if (!step) {
        const focusMatches = focusMatchesMove(state);
        finish(focusMatches, focusMatches ? "" : "Another window has keyboard focus");
        return;
      }
      const actions = {
        activate: () => NiriActions.focusWindow(windowId),
        left: () => NiriActions.consumeOrExpelWindowLeft(windowId),
        right: () => NiriActions.consumeOrExpelWindowRight(windowId),
        consume: () => NiriActions.consumeWindowIntoColumn(),
        column: () => NiriActions.moveColumnToIndex(String(step.index)),
        up: () => NiriActions.moveWindowUp(),
        down: () => NiriActions.moveWindowDown()
      };
      root.request("Move window to position (" + step.action + ")", actions[step.action], (ok, error) => {
        if (!ok) {
          failAfterAction(error);
          return;
        }
        // The two queries can straddle niri's publication of this action.
        // Accept only the complete postcondition; poll without redoing the
        // action if each query still shows either its old or expected value.
        const deadline = Date.now() + 1000;
        function confirm() {
          snapshot((after, queryError) => {
            if (!after) {
              finish(false, queryError);
              return;
            }
            const layoutReached = NiriRowMove.sameLayout(after.columns, step.columns);
            const selectionReached = after.activeId === step.activeId;
            // After activation the Windows reply may still show the old focused toplevel.
            const focusConsistent = step.action !== "activate" || focusMatchesMove(after);
            if (layoutReached && selectionReached && focusConsistent) {
              advance(after);
            } else if (Date.now() < deadline && (layoutReached || NiriRowMove.sameLayout(after.columns, state.columns)) && (selectionReached || after.activeId === state.activeId) && (focusConsistent || after.focusedId === state.focusedId)) {
              retryObservation(confirm);
            } else {
              finish(false, "Positioned move did not reach its expected state");
            }
          });
        }
        confirm();
      }, current);
    }
    // Returning to the origin must not focus or move.
    snapshot((state, error) => {
      if (!state)
        finish(false, error);
      else if (!matchesBeforeMove(state))
        finish(false, "Workspace layout changed before the move");
      else if (transfer)
        transferToTarget();
      else if (NiriRowMove.sameLayout(state.columns, final))
        finish(true, "");
      else
        advance(state);
    });
  }

  function turnOffMonitors() {
    request("turnOffMonitors", () => NiriActions.sendAction({
                                                              PowerOffMonitors: {}
                                                            }));
  }
  function turnOnMonitors() {
    request("turnOnMonitors", () => NiriActions.sendAction({
                                                             PowerOnMonitors: {}
                                                           }));
  }
  function logout() {
    request("logout", () => NiriActions.sendAction({
                                                     Quit: {
                                                       skip_confirmation: true
                                                     }
                                                   }));
  }
  function cycleKeyboardLayout() {
    request("cycleKeyboardLayout", () => NiriActions.sendAction({
                                                                  SwitchLayout: {
                                                                    layout: "Next"
                                                                  }
                                                                }));
  }
  function getFocusedScreen() {
    return null;
  }
  function spawn(command) {
    // This action uses no stream state. NiriQml owns endpoint cancellation.
    request("spawn", () => NiriActions.spawn(command));
  }

  // Handled acknowledges processing, not motion. Compare a before/after query
  // pair and never use the stream cache to infer the effect of a request.
  function navigateEdge(output, edge, requestId, completed) {
    if (_edgeNavigationBusy || !ready) {
      completed({
                  requestId,
                  outcome: "unknown"
                });
      return;
    }
    _edgeNavigationBusy = true;
    const current = currentStateGuard();
    let finished = false;
    function finish(outcome) {
      if (finished)
        return;
      finished = true;
      root._edgeNavigationBusy = false;
      completed({
                  requestId,
                  outcome
                });
    }
    function receive(send, consume) {
      root.request("Edge navigation", send, (ok, error, value) => {
        if (!ok) {
          finish("error");
          return;
        }
        try {
          consume(value);
        } catch (error) {
          Logger.w("NiriIpcBackend", "Edge navigation failed:", error);
          finish("error");
        }
      }, current);
    }
    function snapshot(consume) {
      receive(() => NiriRequests.workspaces(), workspaceList => {
        const rows = Array.from(workspaceList, root.extractWorkspace);
        receive(() => NiriRequests.windows(), windowList => consume(rows, Array.from(windowList, root.extractWindow)));
      });
    }
    function navigate() {
      snapshot((workspaceList, windowList) => {
        const target = EdgeNavigation.resolve(output, edge, workspaceList, windowList);
        if (target.kind !== "navigate") {
          finish(target.kind);
          return;
        }
        const actions = {
          left: "FocusColumnLeft",
          right: "FocusColumnRight",
          top: "FocusWorkspaceUp",
          bottom: "FocusWorkspaceDown"
        };
        const action = {};
        action[actions[edge]] = {};
        receive(() => NiriActions.sendAction(action), () => {
          snapshot((afterWorkspaces, afterWindows) => finish(EdgeNavigation.outcome(target, afterWorkspaces, afterWindows)));
        });
      });
    }
    receive(() => NiriRequests.workspaces(), workspaceList => {
      const focused = Array.from(workspaceList).find(ws => ws.isFocused);
      if (focused?.output === output)
        navigate();
      else
        receive(() => NiriActions.sendAction({
                                               FocusMonitor: {
                                                 output: output
                                               }
                                             }), navigate);
    });
  }
}
