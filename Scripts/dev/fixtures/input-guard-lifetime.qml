import QtQuick
import Quickshell
import qs.Scripts.dev.fixtures
import qs.Widgets

// The runner also fails on any type error in the log, so every step says that
// the guards logged none.
ShellRoot {
  id: root

  property int ended: 0
  property int expected: 0
  property var kept: []
  property var planned: []
  property Item lateTarget: null
  property bool wanted: true

  FloatingWindow {
    id: window
    implicitWidth: 400
    implicitHeight: 200
    Item {
      id: holder
      anchors.fill: parent
      Item {
        id: outside
      }
      Item {
        id: guarded
        enabled: root.wanted
        Item {
          id: field
        }
        NInputGuard {
          id: fieldGuard
          target: guarded
          focusTarget: field
          focusOwner: outside
          focusOnActivation: true
        }
      }
      Loader {
        id: page
        active: false
        sourceComponent: row
      }
      Loader {
        id: orphan
        active: false
        sourceComponent: Item {
          property alias guard: orphanGuard
          NInputGuard {
            id: orphanGuard
            target: root.lateTarget
          }
          Component.onDestruction: root.ended++
        }
      }
    }
  }

  Component {
    id: plain
    Item {}
  }
  Component {
    id: row
    Item {
      id: rowItem
      property alias guard: rowGuard
      width: 10
      height: 10
      NInputGuard {
        id: rowGuard
        target: rowItem
      }
      Component.onDestruction: root.ended++
    }
  }
  Component {
    id: shortcutWindow
    FloatingWindow {
      id: shortcuts
      visible: false
      NScopedShortcut {
        scope: shortcuts.contentItem
        sequence: "F1"
      }
      NScopedShortcut {
        scope: shortcuts.contentItem
        sequence: "F2"
      }
    }
  }
  Component {
    id: replaced
    Item {
      id: replacedItem
      NInputGuard {
        target: replacedItem
      }
      Component.onCompleted: page.sourceComponent = row
      Component.onDestruction: root.ended++
    }
  }

  FixtureSteps {
    id: steps
  }
  HeldObjects {
    id: held
  }
  Component.onCompleted: steps.start(plan())

  // A guard that was destroyed, or lost what it is made of, is not intact.
  function intact(guard: var): bool {
    return typeof guard?.settleFocus === "function" && typeof guard.updateOwnership === "function" && guard.target !== null && guard.surfaceAvailable;
  }

  // Allocates enough to start collections while guards are being created
  function litter(count: int): void {
    let last = null;
    for (let i = 0; i < count; i++)
      last = {
        index: i,
        values: [i, String(i)]
      };
  }

  function fill(): void {
    for (const old of kept)
      old.destroy();
    kept = [];
    const next = [];
    for (let i = 0; i < 40; i++) {
      next.push(row.createObject(holder));
      litter(4000);
    }
    kept = next;
  }

  function state(): var {
    return {
      ended: root.ended,
      expected: root.expected,
      intact: kept.filter(item => intact(item.guard)).length,
      kept: kept.length,
      focus: [outside.activeFocus, field.activeFocus],
      enabled: guarded.enabled,
      held: held.count()
    };
  }

  function add(name: string, act: var, until: var, settle: int): void {
    planned.push({
                   name: name,
                   act: act,
                   until: until,
                   settle: settle,
                   detail: state
                 });
  }

  function gone(count: int): var {
    root.expected += count;
    const total = root.expected;
    return () => root.ended === total;
  }

  function openAndClose(): void {
    for (let i = 0; i < 20; i++) {
      page.active = true;
      page.active = false;
    }
  }

  function closeDuringTurn(): void {
    page.active = true;
    page.item.visible = false;
    page.item.visible = true;
    page.active = false;
  }

  function replaceWhileLoading(): void {
    page.sourceComponent = replaced;
    page.active = true;
  }

  function destroyTargetFirst(): void {
    root.lateTarget = plain.createObject(holder);
    orphan.active = true;
    root.lateTarget.destroy();
  }

  function targetGone(): bool {
    return root.lateTarget === null && orphan.item?.guard.target === null && !orphan.item.guard.acceptsKeys;
  }

  function allIntact(): bool {
    return kept.length === 40 && kept.every(item => intact(item.guard));
  }

  function openWindows(): void {
    clearKept();
    for (let i = 0; i < 30; i++)
      kept.push(shortcutWindow.createObject(root));
  }

  function clearKept(): void {
    for (const old of kept)
      old.destroy();
    kept = [];
  }

  function plan(): var {
    add("the guarded field gets the focus with its window", null, () => holder.Window.active && field.activeFocus, 0);
    add("hiding it disables it and returns the focus", () => guarded.visible = false, () => !guarded.enabled && outside.activeFocus, 0);
    add("showing it enables it and focuses it again", () => guarded.visible = true, () => guarded.enabled && field.activeFocus, 0);
    add("the caller's own enabled binding is back", () => root.wanted = false, () => !guarded.enabled, 0);
    add("and still follows its value", () => root.wanted = true, () => guarded.enabled, 0);
    add("rows destroyed with their first turn queued", openAndClose, gone(20), 2);
    add("a row destroyed with a focus turn pending", closeDuringTurn, gone(1), 2);
    add("a page replaced while it loads", replaceWhileLoading, gone(1), 2);
    add("the page that replaced it has a working guard", null, () => intact(page.item?.guard), 0);
    add("and goes", () => page.active = false, gone(1), 2);
    add("only the guard that is left is held", null, () => held.are([fieldGuard]), 0);
    add("a target destroyed before its guard", destroyTargetFirst, targetGone, 2);
    add("the guard without a target goes", () => orphan.active = false, gone(1), 2);
    for (let round = 1; round <= 8; round++)
      add("guards created during garbage collection work, round " + round, fill, allIntact, 6);
    add("and still do after a full collection", () => gc(), allIntact, 2);
    add("every guard in use is held, and no other", null, () => held.are(kept.map(item => item.guard).concat([fieldGuard])), 0);
    for (let round = 1; round <= 5; round++)
      add("windows of guards are held, round " + round, openWindows, () => held.count() === 61, 0);
    add("and let go when they are gone", clearKept, () => held.are([fieldGuard]), 0);
    return planned;
  }
}
