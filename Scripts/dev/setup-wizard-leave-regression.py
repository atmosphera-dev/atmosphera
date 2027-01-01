#!/usr/bin/env python3
"""The setup wizard can always be left: after a failure, and while something takes too long (VM only)."""
import deploy_probe
from qml_tree import TreeTest

SCENARIOS = ('wellSkip', 'failedSkip', 'failedBack', 'failedAgain', 'failedLater', 'startFailed', 'startHangs', 'foreignFailed', 'foreignFailsLater',
             'twoSkipped', 'firstSkippedEnds', 'laterChoiceKept', 'slow', 'wallpaperGone', 'wallpaperGoneAhead', 'suggestionGoneAhead', 'unsaved', 'reopened', 'plainWords')
RULES = r'''
  Component.onCompleted: {
    const on = (state, more) => Status.message(Object.assign({state: state}, more), false);
    check("nothing to say when all is well", [on("Idle", {applied: true}), on("Idle")], ["", ""]);
    check("a stored style that is not in use", on("Idle", {applied: false}), "bindings.status.unapplied");
    check("while it runs", [on("Running"), on("WaitingStartup"), Status.message({state: "Running"}, true)], ["bindings.status.running", "bindings.status.running", "bindings.status.slow"]);
    check("what has failed", [on("Stopped", {stage: "deploy"}), on("Stopped", {stage: "setup-save"}), on("Stopped")], ["bindings.status.failed", "bindings.status.setup-failed", "bindings.status.failed"]);
    const reason = (stage, error) => Status.reason(stage, error).replace("bindings.reason.", "");
    check("the keyd file, from the shell and from the script", [reason("startup", "Managed keyd layer is not writable"), reason("deploy", "managed keyd layer is not writable")], ["keyd", "keyd"]);
    check("a wallpaper and the disk", [reason("setup-save", "setup-wallpaper-unavailable"), reason("save", "lock-failed"), reason("setup-save", "io")], ["wallpaper", "unsaved", "unsaved"]);
    check("system services", ["systemd job failed: timeout", "Job for xremap-atmosphera.service failed because", "xremap start did not reach active state for the admitted session", "Startup xremap did not reach active"].map(error => reason("deploy", error)), ["service", "service", "service", "service"]);
    check("words that only we know", ["Child failed (exit 1, status 0)", "Concurrent niri generation rejected", "Startup owner unavailable", "Session generation/handoff failed", "Worker failed (exit 1, status 0)", "A niri handoff is already pending", "Current niri peer credentials are unavailable"].filter(error => reason("deploy", error) !== "unexpected"), []);
    check("others speak for themselves", [reason("deploy", "config.kdl:3: unexpected node"), reason("deploy", "")], ["", ""]);
    const problem = (stderr, error) => Deployment.problem({stderr: stderr, error: error ?? "Child failed"});
    check("the script's last word", problem("[bindings-apply] environment: macos\n[bindings-apply] managed keyd layer is not writable\n\n"), "managed keyd layer is not writable");
    check("or that of a program it runs", problem("[bindings-apply] environment: macos\nJob for a.service failed\n"), "Job for a.service failed");
    check("or how it ended", problem(" \n"), "Child failed");
    finish();
  }
'''


class RulesTest(TreeTest):
    def runTest(self):
        tree = self.tree()
        tree.product('Helpers')
        tree.shell('import "Helpers/BindingsStatus.js" as Status\nimport "Helpers/BindingsDeployment.js" as Deployment', RULES)
        self.assertShellPasses(tree)


if __name__ == '__main__':
    raise SystemExit(deploy_probe.main(__doc__, 'SETUP_WIZARD_LEAVE', 'setup-wizard-leave.qml', SCENARIOS, RulesTest))
