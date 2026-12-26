import QtQuick
import Quickshell
import qs.Scripts.dev.fixtures
import qs.Widgets

// Guards whose values and functions are cleared before they go. The runner adds
// "cleared" to the tested guard, and fails on any type error in the log.
ShellRoot {
  id: root

  property int ended: 0

  FloatingWindow {
    implicitWidth: 400
    implicitHeight: 200
    Item {
      id: holder
      anchors.fill: parent
      Loader {
        id: page
        active: false
        sourceComponent: Item {
          id: row
          property alias guard: rowGuard
          NInputGuard {
            id: rowGuard
            target: row
          }
          Component.onDestruction: root.ended++
        }
      }
    }
  }

  FixtureSteps {
    id: steps
  }
  Component.onCompleted: steps.start(plan())

  function open(): void {
    page.active = true;
  }

  function settled(): bool {
    return holder.Window.active && page.item.guard.acceptsKeys;
  }

  function clearWithTurnDue(): void {
    page.item.visible = false;
    page.item.visible = true;
    page.item.guard.cleared = true;
  }

  // Everything the guard watches changes.
  function disturb(): void {
    const item = page.item;
    item.guard.cleared = true;
    item.enabled = false;
    item.enabled = true;
    item.forceActiveFocus();
    holder.forceActiveFocus();
    item.guard.manageEnabled = false;
    item.guard.active = false;
    item.guard.active = true;
  }

  function goesQuietly(name: string, act: var, count: int): var {
    return [
          {
            name: name + ": a working guard",
            act: open,
            until: settled,
            settle: 2
          },
          {
            name: name,
            act: act,
            until: () => true,
            settle: 2
          },
          {
            name: name + ": it goes",
            act: () => page.active = false,
            until: () => root.ended === count,
            settle: 2
          }
        ];
  }

  function plan(): var {
    return goesQuietly("cleared with a focus turn due", clearWithTurnDue, 1).concat(goesQuietly("cleared, then disturbed", disturb, 2));
  }
}
