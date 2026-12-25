import QtQuick

// What a lock screen sees as its lockContext in the preview. It has the fields
// and signals of LockAuth that lock screens use, but nothing behind them: no
// PAM, no fingerprint reader, no process. Submitting a password does nothing.
QtObject {
  // Lock screens leave the session alone when this is set. LockAuth doesn't have it.
  readonly property bool preview: true
  property string passwordText: ""
  readonly property bool passwordEditable: true
  property bool waitingForPassword: false
  property bool unlockInProgress: false
  property bool showFailure: false
  property bool showInfo: false
  property string errorMessage: ""
  property string infoMessage: ""

  // A lock screen may emit this itself to close the preview.
  signal unlocked
  signal failed

  function tryUnlock() {
    return false;
  }
}
