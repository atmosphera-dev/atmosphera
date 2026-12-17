import QtQuick
import Quickshell
import "../../../Helpers/DevModeReload.js" as DevModeReload
import "../../../Helpers/PluginSourceIdentity.js" as SourceIdentity

ShellRoot {
  id: root

  function expect(condition, message) {
    if (!condition)
      throw new Error(message);
  }

  function checkSystemIdentity() {
    const installed = "/etc/xdg/quickshell/atmosphera";
    const merged = "/home/tester/.local/share/atmosphera/devmode/merged";
    const resolved = SourceIdentity.systemShellDir(merged, " " + installed + "\n");
    expect(resolved === installed, "The system directory should be trimmed and preferred.");
    expect(SourceIdentity.systemShellDir(merged, "") === merged, "An empty environment value should fall back.");
    expect(SourceIdentity.systemShellDir(merged, "  ") === merged, "Whitespace should fall back.");
    expect(SourceIdentity.systemShellDir(merged, undefined) === merged, "An unset environment value should fall back.");
    expect(SourceIdentity.systemShellDir(merged, null) === merged, "A null environment value should fall back.");
    expect(SourceIdentity.builtinPath(resolved) === installed + "/builtin/plugins", "Distribution must resolve to the system directory.");
    const ordinarySource = SourceIdentity.builtinUrl(SourceIdentity.systemShellDir(installed, ""));
    const devmodeSource = SourceIdentity.builtinUrl(resolved);
    expect(ordinarySource === devmodeSource, "The built-in URL must be identical across launch routes.");
    expect(SourceIdentity.sourceHash(ordinarySource) === SourceIdentity.sourceHash(devmodeSource), "The built-in source hash must be identical across launch routes.");
  }

  function checkReloadDedupe() {
    const first = DevModeReload.shouldReportReloadFailure(null, "parse error", 1000);
    expect(first.report, "The first error should be reported.");
    const duplicate = DevModeReload.shouldReportReloadFailure(first.nextState, "parse error", 1001);
    expect(!duplicate.report, "The second emission for one failure should be suppressed.");
    expect(duplicate.nextState.reportedAtMs === 1000, "Suppression should not move the last report time.");
    const different = DevModeReload.shouldReportReloadFailure(duplicate.nextState, "another error", 1002);
    expect(different.report, "A different error should be reported immediately.");
    const later = DevModeReload.shouldReportReloadFailure(duplicate.nextState, "parse error", 2500);
    expect(later.report, "An identical error at the end of the deduplication window should be reported again.");
    const custom = DevModeReload.shouldReportReloadFailure(first.nextState, "parse error", 1100, 100);
    expect(custom.report, "A caller-supplied window should take precedence.");
  }

  function runChecks() {
    try {
      checkSystemIdentity();
      checkReloadDedupe();
      console.info("DEVMODE_QML_UNITS_OK");
      Qt.exit(0);
    } catch (error) {
      console.error("DEVMODE_QML_UNITS_FAIL:", error.message);
      Qt.exit(1);
    }
  }

  Component.onCompleted: Qt.callLater(root.runChecks)
}
