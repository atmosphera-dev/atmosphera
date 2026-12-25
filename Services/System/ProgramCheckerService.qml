pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/ProgramCheckRun.js" as Checks
import qs.Commons
import qs.Services.Theming

// Service to check if various programs are available on the system
Singleton {
  id: root

  // Program availability properties
  property bool bluetoothctlAvailable: false
  property bool wlsunsetAvailable: false
  property bool gnomeCalendarAvailable: false
  property bool pythonAvailable: false
  property bool wtypeAvailable: false

  // Programs to check - maps property names to commands
  readonly property var programsToCheck: ({
                                            "bluetoothctlAvailable": ["sh", "-c", "command -v bluetoothctl"],
                                            "wlsunsetAvailable": ["sh", "-c", "command -v wlsunset"],
                                            "gnomeCalendarAvailable": ["sh", "-c", "command -v gnome-calendar"],
                                            "wtypeAvailable": ["sh", "-c", "command -v wtype"],
                                            "pythonAvailable": ["sh", "-c", "command -v python3"]
                                          })

  // Discord client auto-detection
  property var availableDiscordClients: []

  // Code client auto-detection
  property var availableCodeClients: []

  // Emacs client auto-detection
  property var availableEmacsClients: []

  // Signal emitted when all checks are complete
  signal checksCompleted

  // disable Night Light in settings if wlsunset is not available
  onChecksCompleted: {
    if (!wlsunsetAvailable && Settings.data.nightLight.enabled) {
      Settings.data.nightLight.enabled = false;
    }
  }

  onWlsunsetAvailableChanged: {
    if (!wlsunsetAvailable && Settings.data.nightLight.enabled) {
      Settings.data.nightLight.enabled = false;
    }
  }

  readonly property var _checks: Checks.create(_launch, _publish, _finishRound)
  // The newest detection of each kind of client
  property var _detections: ({})

  function _launch(command, done) {
    OwnedProcess.run(root, command, null, result => done(result.success));
  }

  function _publish(programProperty, available) {
    root[programProperty] = available;
  }

  function _finishRound() {
    // Run Discord, Code and Emacs client detection after all checks are complete
    detectDiscordClient();
    detectCodeClient();
    detectEmacsClient();
    checksCompleted();
  }

  // Finds the clients whose config directory exists. `clients` reads the current
  // list, because it can change while the directories are being checked.
  function _detect(kind, clients, pathOf, publish) {
    const rows = clients().slice();
    const detection = {};
    _detections[kind] = detection;
    OwnedProcess.run(root, Checks.directoryCommand(rows.map(pathOf), Quickshell.env("HOME")), null, result => {
      if (_detections[kind] !== detection)
        return;
      if (JSON.stringify(clients()) !== JSON.stringify(rows)) {
        _detect(kind, clients, pathOf, publish);
        return;
      }
      if (!result.success)
        Logger.w("ProgramChecker", "Could not look for", kind, "clients:", result.error);
      const found = result.success ? Checks.present(rows, result.stdout) : [];
      Logger.d("ProgramChecker", `Detected ${kind} clients:`, found.map(client => client.name).join(", ") || "none");
      publish(found);
    });
  }

  function detectDiscordClient() {
    _detect("Discord", () => TemplateRegistry.discordClients, client => client.configPath, found => availableDiscordClients = found);
  }

  function detectCodeClient() {
    _detect("Code", () => TemplateRegistry.codeClients, client => client.configPath, found => availableCodeClients = found);
  }

  function detectEmacsClient() {
    _detect("Emacs", () => TemplateRegistry.emacsClients, client => client.path, found => availableEmacsClients = found);
  }

  // Function to run all program checks
  function checkAllPrograms() {
    // Detections started for an earlier round end without a result.
    _detections = {};
    _checks.all(programsToCheck);
  }

  // Function to check a specific program
  function checkProgram(programProperty) {
    if (!programsToCheck.hasOwnProperty(programProperty)) {
      Logger.w("ProgramChecker", "Unknown program property:", programProperty);
      return;
    }
    _checks.one(programProperty, programsToCheck[programProperty]);
  }

  // Manual function to test Discord detection (for debugging)
  function testDiscordDetection() {
    Logger.d("ProgramChecker", "Testing Discord detection...");
    Logger.d("ProgramChecker", "HOME:", Quickshell.env("HOME"));

    // Test each client directory
    for (var i = 0; i < TemplateRegistry.discordClients.length; i++) {
      var client = TemplateRegistry.discordClients[i];
      var configDir = client.configPath.replace("~", Quickshell.env("HOME"));
      Logger.d("ProgramChecker", "Checking:", configDir);
    }

    detectDiscordClient();
  }

  // Initialize checks when service is created
  Component.onCompleted: {
    checkAllPrograms();
  }
}
