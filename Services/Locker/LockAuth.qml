pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Pam

// Lock-only authentication. Presentation and preferences are supplied by the
// consumer; this component never imports the shell, its settings or plugins.
Scope {
  id: root

  required property string username
  property string pamConfig: Quickshell.env("ATMOSPHERA_PAM_SERVICE") || "login"
  readonly property string pamConfigDirectory: "/etc/pam.d"
  property bool autoStartAuth: false
  property bool allowPasswordWithFingerprint: false
  property bool retainPendingEdits: false
  property string passwordPrompt: "Password"
  property string failureMessage: "Authentication failed"
  property string timeoutMessage: "Authentication timed out. Please try again."
  readonly property int inactivityTimeoutMs: {
    const value = Number(Quickshell.env("ATMOSPHERA_PAM_INACTIVITY_TIMEOUT_MS"));
    return Number.isInteger(value) && value > 0 && value <= 2147483647 ? value : 15000;
  }
  property bool enabled: true
  property bool pamReady: false
  property Attempt _attempt: null
  property bool _clearingAfterTimeout: false

  property string passwordText: ""
  property bool waitingForPassword: false
  property bool unlockInProgress: false
  readonly property bool passwordEditable: retainPendingEdits || !unlockInProgress
  property bool showFailure: false
  property bool showInfo: false
  property string errorMessage: ""
  property string infoMessage: ""

  signal unlocked
  signal failed
  signal diagnostic(string message)

  function startAutomaticAuth() {
    if (autoStartAuth && passwordText === "" && !_clearingAfterTimeout)
      _startAttempt();
  }

  // Revocation precedes teardown/handover. Clearing text cannot restart PAM
  // after revocation, and a queued completion cannot authorize an unlock.
  function retire() {
    enabled = false;
    _endAttempt(_attempt);
    detectPamServiceProc.running = false;
    occupyFingerprintSensorProc.running = false;
    passwordText = "";
    waitingForPassword = false;
    unlockInProgress = false;
  }

  onEnabledChanged: {
    if (enabled)
      startAutomaticAuth();
    else {
      _endAttempt(_attempt);
      occupyFingerprintSensorProc.running = false;
      waitingForPassword = false;
      unlockInProgress = false;
    }
  }
  onPamReadyChanged: startAutomaticAuth()
  onShowInfoChanged: if (showInfo)
                       showFailure = false
  onShowFailureChanged: if (showFailure)
                          showInfo = false

  Component.onCompleted: {
    if (Quickshell.env("ATMOSPHERA_PAM_SERVICE"))
      pamReady = true;
    else
      detectPamServiceProc.running = true;
  }

  Process {
    id: detectPamServiceProc
    command: ["sh", "-c", "if [ -f /etc/pam.d/login ]; then echo login; elif [ -f /etc/pam.d/system-auth ]; then echo system-auth; elif [ -f /etc/pam.d/common-auth ]; then echo common-auth; else echo login; fi"]
    stdout: StdioCollector {
      id: pamServiceOutput
    }
    onExited: function (code) {
      const service = String(pamServiceOutput.text || "").trim();
      if (code === 0 && service !== "")
        root.pamConfig = service;
      root.pamReady = true;
      root.diagnostic("PAM service: " + root.pamConfig);
    }
  }

  onPasswordTextChanged: {
    if (!enabled || (retainPendingEdits && unlockInProgress))
      return;
    if (passwordText !== "") {
      showInfo = false;
      showFailure = false;
      if (!waitingForPassword)
        _endAttempt(_attempt);
      if (allowPasswordWithFingerprint)
        occupyFingerprintSensorProc.running = true;
    } else {
      occupyFingerprintSensorProc.running = false;
      startAutomaticAuth();
    }
  }

  function tryUnlock() {
    if (!enabled || !pamReady || unlockInProgress)
      return;
    if (waitingForPassword && _attempt) {
      const response = passwordText;
      _respond(_attempt, response, retainPendingEdits);
      return;
    }
    diagnostic("Starting PAM authentication");
    const attempt = _startAttempt();
    if (attempt && retainPendingEdits && passwordText !== "") {
      attempt.submitted = true;
      attempt.pendingResponse = passwordText;
      unlockInProgress = true;
      passwordText = "";
    }
  }

  function _startAttempt() {
    if (!enabled || !pamReady || _attempt)
      return null;
    const attempt = attemptFactory.createObject(root) as Attempt;
    if (!attempt) {
      _fail(failureMessage, retainPendingEdits);
      return null;
    }
    _attempt = attempt;
    attempt.watchdog.start();
    if (!attempt.start()) {
      // A draft not accepted by PAM still belongs to the editor.
      if (_endAttempt(attempt))
        _fail(failureMessage, retainPendingEdits);
      return null;
    }
    return attempt;
  }

  function _endAttempt(attempt) {
    if (!attempt || _attempt !== attempt)
      return false;
    // Revoke all callbacks before abort(), including queued completion.
    _attempt = null;
    attempt.watchdog.stop();
    attempt.pendingResponse = "";
    attempt.abort();
    attempt.destroy();
    waitingForPassword = false;
    unlockInProgress = false;
    return true;
  }

  function _respond(attempt, response, clearDraft) {
    unlockInProgress = true;
    waitingForPassword = false;
    showInfo = false;
    if (clearDraft) {
      attempt.submitted = true;
      passwordText = "";
    }
    attempt.watchdog.restart();
    attempt.respond(response);
  }

  function _fail(message, keepDraft) {
    if (!keepDraft)
      passwordText = "";
    errorMessage = message;
    showFailure = true;
    failed();
  }

  function _timeout(attempt) {
    if (!enabled || _attempt !== attempt)
      return;
    // The response belongs to the expired attempt; an unsubmitted draft
    // belongs to the editor and may predate the first explicit submission.
    _endAttempt(attempt);
    // Clearing an expired attempt must not silently launch an automatic retry.
    _clearingAfterTimeout = true;
    infoMessage = "";
    _fail(timeoutMessage, retainPendingEdits);
    _clearingAfterTimeout = false;
    diagnostic("PAM authentication timed out");
  }

  Process {
    id: occupyFingerprintSensorProc
    command: ["fprintd-verify"]
  }

  Component {
    id: attemptFactory
    Attempt {}
  }

  component Attempt: PamContext {
    id: pam
    property bool submitted: false
    property string pendingResponse: ""
    property Timer watchdog: Timer {
      interval: root.inactivityTimeoutMs
      onTriggered: root._timeout(pam)
    }

    configDirectory: root.pamConfigDirectory
    config: root.pamConfig
    user: root.username

    onPamMessage: {
      if (!root.enabled || root._attempt !== pam)
        return;
      watchdog.restart();
      if (responseRequired) {
        if (pendingResponse !== "") {
          const response = pendingResponse;
          pendingResponse = "";
          root._respond(pam, response, false);
        } else if (!root.retainPendingEdits && root.passwordText !== "") {
          root._respond(pam, root.passwordText, false);
        } else {
          root.unlockInProgress = false;
          root.waitingForPassword = true;
          root.infoMessage = root.passwordPrompt;
          root.showInfo = true;
        }
      } else if (messageIsError) {
        root.errorMessage = message;
        root.showFailure = true;
      } else {
        root.infoMessage = message;
        root.showInfo = true;
      }
    }

    onCompleted: result => {
      const keepDraft = root.retainPendingEdits && submitted;
      if (!root.enabled || !root._endAttempt(pam))
        return;
      if (result === PamResult.Success) {
        root.diagnostic("Authentication successful");
        root.unlocked();
      } else {
        root._fail(root.failureMessage, keepDraft);
      }
    }

    onError: {
      const keepDraft = root.retainPendingEdits && submitted;
      const detail = message || "Authentication error";
      if (root.enabled && root._endAttempt(pam))
        root._fail(detail, keepDraft);
    }
  }
}
