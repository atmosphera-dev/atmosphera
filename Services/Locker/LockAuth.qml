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
  property bool enabled: true
  property bool pamReady: false

  property string passwordText: ""
  property bool waitingForPassword: false
  property bool unlockInProgress: false
  readonly property bool passwordEditable: retainPendingEdits || !unlockInProgress
  property bool showFailure: false
  property bool showInfo: false
  property string errorMessage: ""
  property string infoMessage: ""
  property bool _submittedAttempt: false
  property string _pendingResponse: ""

  signal unlocked
  signal failed
  signal diagnostic(string message)

  function startAutomaticAuth() {
    if (enabled && pamReady && autoStartAuth && passwordText === "")
      pam.start();
  }

  // Revocation precedes teardown/handover. Clearing text cannot restart PAM
  // after revocation, and a queued completion cannot authorize an unlock.
  function retire() {
    enabled = false;
    pam.abort();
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
      pam.abort();
      occupyFingerprintSensorProc.running = false;
      waitingForPassword = false;
      unlockInProgress = false;
      _submittedAttempt = false;
      _pendingResponse = "";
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
        pam.abort();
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
    if (waitingForPassword) {
      const response = passwordText;
      unlockInProgress = true;
      waitingForPassword = false;
      showInfo = false;
      if (retainPendingEdits) {
        _submittedAttempt = true;
        passwordText = "";
      }
      pam.respond(response);
      return;
    }
    root.diagnostic("Starting PAM authentication");
    // PAM can refuse to start without a completion signal. In that case the
    // draft still belongs to the editor, and a later submit can retry.
    if (!pam.start())
      return;
    if (retainPendingEdits && passwordText !== "") {
      _submittedAttempt = true;
      _pendingResponse = passwordText;
      unlockInProgress = true;
      passwordText = "";
    }
  }

  Process {
    id: occupyFingerprintSensorProc
    command: ["fprintd-verify"]
  }

  PamContext {
    id: pam
    configDirectory: root.pamConfigDirectory
    config: root.pamConfig
    user: root.username

    onPamMessage: {
      if (!root.enabled)
        return;
      if (responseRequired) {
        if (root._pendingResponse !== "") {
          const response = root._pendingResponse;
          root._pendingResponse = "";
          respond(response);
        } else if (!root.retainPendingEdits && root.passwordText !== "") {
          respond(root.passwordText);
          root.unlockInProgress = true;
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
      if (!root.enabled)
        return;
      const hadSubmittedPassword = root._submittedAttempt;
      root._submittedAttempt = false;
      root._pendingResponse = "";
      root.waitingForPassword = false;
      root.unlockInProgress = false;
      if (result === PamResult.Success) {
        root.diagnostic("Authentication successful");
        root.unlocked();
      } else {
        if (!root.retainPendingEdits || !hadSubmittedPassword)
          root.passwordText = "";
        root.errorMessage = root.failureMessage;
        root.showFailure = true;
        root.failed();
      }
    }

    onError: {
      if (!root.enabled)
        return;
      root.errorMessage = message || "Authentication error";
      root.showFailure = true;
    }
  }
}
