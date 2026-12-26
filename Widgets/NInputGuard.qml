import QtQuick
import "../Helpers/ObjectsInUse.js" as ObjectsInUse

// One ownership predicate for focus-based Keys and window-scoped Shortcuts.
// Logical hiding temporarily overrides enabled, restoring the caller's binding.
// Native inactivity affects only keyboard eligibility, never pointer/style state.
QtObject {
  id: root
  required property Item target
  property bool active: true
  property bool manageEnabled: true
  property Item focusOwner: null
  property Item focusTarget: target
  property bool focusOnActivation: false
  readonly property bool surfaceAvailable: active && !!target && target.visible && !!target.Window.window && target.Window.window.visible
  readonly property bool ownsKeys: !!_lifetime && keyboardEligible()
  readonly property bool acceptsKeys: ownsKeys && target.enabled
  property Item _focusedItem: null
  property Item _resumeItem: null
  property bool _returnPending: false
  property bool _suppress: false
  // Qt can clear a guard's values and functions before the guard itself goes, and
  // its children still deliver. So whatever Qt calls looks here first.
  readonly property var _lifetime: ({
                                      alive: true,
                                      ready: false
                                    })

  // The deferred turn belongs to this guard, so deleting a row cancels it.
  // Use it by id: Qt's garbage collector can make the property read as null
  // while the timer still exists.
  property Timer _focusTurn: Timer {
    id: focusTurn
    interval: 0
    onTriggered: {
      const lifetime = root._lifetime;
      if (!lifetime)
        console.warn("NInputGuard: Qt cleared a guard that is in use, its item gets no keyboard focus or shortcuts");
      else if (lifetime.alive)
        root.settleFocus();
    }
  }

  function queueFocus() {
    if (_lifetime && _lifetime.alive && _lifetime.ready)
      focusTurn.restart();
  }

  function keyboardEligible() {
    return surfaceAvailable && target.Window.active;
  }

  function updateSuppression() {
    if (!target || !manageEnabled || surfaceAvailable) {
      _suppress = false;
    } else if (target.enabled) {
      // An already-disabled ancestor provides the protection. Do not capture
      // its effective false as this item's original local enabled value.
      _suppress = true;
    }
  }

  function rememberFocus() {
    if (!keyboardEligible())
      return;
    const window = target.Window.window;
    const focused = window ? window.activeFocusItem : null;
    let item = focused;
    while (item && item !== target)
      item = item.parent;
    _focusedItem = item === target ? focused : null;
  }

  function settleFocus() {
    // Native focus signals may synchronously destroy this guard. Keep a local
    // lifetime token across those calls; do not look up methods on a dead row.
    const lifetime = _lifetime;
    if (!lifetime.alive || !target)
      return;
    if (_returnPending) {
      _returnPending = false;
      if (focusOwner && focusOwner.visible && focusOwner.enabled && focusOwner.Window.active)
        focusOwner.forceActiveFocus();
      if (!lifetime.alive)
        return;
    }
    if (acceptsKeys) {
      const item = focusOnActivation ? focusTarget : _resumeItem;
      _resumeItem = null;
      if (item && item.visible && item.enabled)
        item.forceActiveFocus();
      if (!lifetime.alive)
        return;
      rememberFocus();
    }
  }

  function updateOwnership() {
    const lifetime = _lifetime;
    if (!lifetime || !lifetime.alive)
      return;
    // Capture the return intent before enabled suppression can clear focus.
    // Either native/logical notification may arrive first; pending return is
    // latched until settleFocus consumes it, never overwritten by the second.
    if (!keyboardEligible()) {
      if (!surfaceAvailable) {
        _returnPending = _returnPending || !!_focusedItem;
        _resumeItem = null;
      } else {
        _resumeItem = _focusedItem;
      }
    }
    updateSuppression();
    if (lifetime.alive)
      queueFocus();
  }
  onOwnsKeysChanged: {
    if (_lifetime?.alive)
      updateOwnership();
  }
  onSurfaceAvailableChanged: {
    if (_lifetime?.alive)
      updateOwnership();
  }
  onManageEnabledChanged: {
    if (_lifetime?.alive)
      updateSuppression();
  }
  // The surface can activate before an owning Loader/ancestor enables its
  // content. Focus requests must settle at effective readiness, not just at
  // the earlier native activation edge.
  onAcceptsKeysChanged: {
    if (acceptsKeys && _lifetime?.alive)
      queueFocus();
  }

  property Binding _enabledGuard: Binding {
    target: root.target
    property: "enabled"
    value: false
    when: root._suppress
    restoreMode: Binding.RestoreBindingOrValue
  }
  property Connections _focusObserver: Connections {
    target: root.target ? root.target.Window.window : null
    function onActiveFocusItemChanged() {
      if (root._lifetime?.alive)
        root.rememberFocus();
    }
  }
  property Connections _enabledObserver: Connections {
    target: root.target
    function onEnabledChanged() {
      if (root._lifetime?.alive)
        root.updateSuppression();
    }
  }
  Component.onCompleted: {
    ObjectsInUse.hold(root);
    const lifetime = _lifetime;
    if (!lifetime)
      return;
    lifetime.ready = true;
    updateSuppression();
    if (!lifetime.alive)
      return;
    rememberFocus();
    queueFocus();
  }
  Component.onDestruction: {
    ObjectsInUse.release(root);
    const lifetime = _lifetime;
    if (lifetime) {
      lifetime.alive = false;
      lifetime.ready = false;
    }
    focusTurn.stop();
  }
}
