import QtQuick
import "../Helpers/ObjectsInUse.js" as ObjectsInUse
import "../Helpers/SettingsReceipts.js" as SettingsReceipts
import "../Helpers/SettingsValues.js" as SettingsValues

QtObject {
  id: root

  // editor.apply(value, callback), editor.discard(). No consumer/Settings import.
  property var editor: null
  property var value: null
  property var inputGuard: null
  property var _initialValue: null
  property bool busy: false
  property bool failed: false
  property bool discardPending: false
  readonly property bool dirty: failed || (inputGuard && inputGuard.dirty) || !SettingsValues.equal(value, _initialValue)
  // Optional admission of the host, as in NPluginSettingsPopup. While an edit is
  // open the host asks requestClose() before it hides or replaces the page.
  property var registerPresentation: null
  property var _releasePresentation: null
  property bool _editing: false
  signal accepted(var value)
  signal closeRequested

  function _endEditing() {
    _editing = false;
    var release = _releasePresentation;
    _releasePresentation = null;
    if (release)
      release();
  }

  Component.onCompleted: ObjectsInUse.hold(root)
  // The page went away with its popup. An Apply that was asked for still finishes.
  Component.onDestruction: {
    ObjectsInUse.release(root);
    _endEditing();
    if (editor)
      editor.discard();
  }

  function begin(handle, initialValue) {
    if (busy)
      return false;
    if (editor)
      editor.discard();
    editor = handle;
    _initialValue = initialValue;
    if (inputGuard)
      inputGuard.reset();
    failed = false;
    discardPending = false;
    _editing = true;
    if (registerPresentation && !_releasePresentation)
      _releasePresentation = registerPresentation(() => root.requestClose());
    return true;
  }

  function apply() {
    if (busy || !editor)
      return;
    if (inputGuard)
      inputGuard.commit();
    // Own the submission across queued completion and later caller mutations.
    var submitted = JSON.parse(JSON.stringify(value));
    var inputFence = inputGuard ? inputGuard.capture() : 0;
    busy = true;
    failed = false;
    try {
      editor.apply(submitted, function (result) {
        root.busy = false;
        if (!SettingsReceipts.acknowledged(result)) {
          root.failed = true;
          return;
        }
        root._initialValue = submitted;
        if (root.inputGuard)
          root.inputGuard.acknowledge(inputFence);
        root._endEditing();
        root.accepted(submitted);
      });
    } catch (error) {
      // Checked ingress can reject synchronously, before there is a receipt.
      busy = false;
      failed = true;
    }
  }

  // Returns whether nothing is left to decide and the popup is closed.
  function requestClose() {
    if (busy)
      return false;
    if (inputGuard)
      inputGuard.commit();
    if (dirty) {
      discardPending = true;
      return false;
    }
    return confirmDiscard();
  }

  function confirmDiscard() {
    if (busy || (editor && editor.discard() === false))
      return false;
    discardPending = false;
    _endEditing();
    closeRequested();
    return true;
  }

  // The popup was hidden without asking. Input that is not saved brings it back.
  function presentationHidden(reopen) {
    if (!_editing || requestClose())
      return;
    var selected = editor;
    Qt.callLater(function () {
      if (root && root._editing && root.editor === selected)
        reopen();
    });
  }
}
