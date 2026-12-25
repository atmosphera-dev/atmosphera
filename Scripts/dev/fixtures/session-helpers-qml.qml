import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Compositor
import qs.Services.Keyboard
import qs.Services.Session

Item {
  id: root

  function check(ok, message) {
    if (!ok)
      console.error("SESSION_PROBE_FAIL: " + message);
    return ok;
  }

  function finish(ok) {
    console.log("SESSION_PROBE: " + (ok ? "PASS" : "FAIL"));
    Qt.exit(ok ? 0 : 1);
  }

  function run(argv, done) {
    const child = commandFactory.createObject(root, {
                                                "command": argv
                                              });
    child.exited.connect(function (code, status) {
      child.destroy();
      done(code === 0 && status === 0);
    });
    child.running = true;
  }

  function handoff() {
    SessionHelpers.init();
    // Wait for one specific reconciliation receipt, then issue both handoffs
    // for the same output path. No elapsed time is part of the assertion.
    waitFor(() => !SessionHelpers._running, function () {
      NiriSessionInit.regenerate("none", function (ok) {
        if (!root.check(ok, "first handoff failed")) {
          root.finish(false);
          return;
        }
        waitFor(() => !SessionHelpers._running, function () {
          const path = NiriSessionInit.activeConfig;
          root.run(["sh", "-c", 'printf \'spawn-at-startup "fcitx5"\\n\' > "$1"', "sh", NiriSessionInit.niriDir + "/nested.kdl"], function (written) {
            if (!root.check(written, "could not change include")) {
              root.finish(false);
              return;
            }
            NiriSessionInit.regenerate("none", function (accepted) {
              const same = root.check(accepted && path !== "" && NiriSessionInit.activeConfig === path, "second handoff did not accept the same path");
              waitFor(() => !SessionHelpers._running, function () {
                const conflict = root.check(SessionHelpers.notice.includes("nested.kdl"), "same-path handoff did not report the new conflict");
                root.run(["touch", Settings.configDir + "reject"], function (marked) {
                  NiriSessionInit.regenerate("none", function (unexpected) {
                    const failed = root.check(marked && !unexpected && !SessionHelpers._running && NiriSessionInit.activeConfig === path, "rejected handoff reconciled or changed active path");
                    root.finish(same && conflict && failed);
                  });
                });
              });
            });
          });
        });
      });
    });
  }

  function migration() {
    InputMethodBinds.importLegacyI18n(function (count, error) {
      const settings = Settings.data.inputMethod;
      const unchanged = root.check(count === 0 && error && !settings.legacyI18nChecked && settings.switches.length === 0, "failed removal published conversion settings");
      root.run(["sh", "-c", 'cmp "$1" "$2/original" && grep -q atmosphera-i18n.kdl "$2/accepted"', "sh", InputMethodBinds.i18nFile, Settings.configDir], function (receipt) {
        const restored = root.check(receipt, "original bytes or accepted include were not restored");
        InputMethodBinds.importLegacyI18n(function (added, retryError) {
          const combos = settings.switches.map(sw => sw.keys[0]);
          const retry = root.check(added === 2 && !retryError && settings.legacyI18nChecked && combos.join(",") === "Alt+Space,Ctrl+Space", "retry did not publish exactly one switch per original chord: " + retryError + " " + combos);
          root.run(["sh", "-c", 'test ! -e "$1" && ! grep -q atmosphera-i18n.kdl "$3" && for backup in "$2"/backups/*; do cmp "$2/original" "$backup" || exit 1; done', "sh", InputMethodBinds.i18nFile, Settings.configDir, NiriSessionInit.activeConfig], function (removed) {
            root.finish(unchanged && restored && retry && root.check(removed, "file not retired with byte-identical backup"));
          });
        });
      });
    });
  }

  function migrationRace() {
    InputMethodBinds.importLegacyI18n(function (added, error) {
      const settings = Settings.data.inputMethod;
      const combos = settings.switches.map(sw => sw.keys[0]);
      root.finish(root.check(added === 1 && !error && settings.legacyI18nChecked && settings.switches[0].target === "edited" && combos.join(",") === "mod1+SPACEBAR,Ctrl+Space", "edit during retirement lost or inserted twice: " + added + " " + combos));
    });
  }

  function migrationNotStarted() {
    InputMethodBinds.importLegacyI18n(function (count, error) {
      const refused = root.check(count === 0 && error && Settings.data.inputMethod.switches.length === 0, "a removal that never started was reported as done");
      root.run(["sh", "-c", 'cmp "$1" "$2/original" && grep -q atmosphera-i18n.kdl "$2/accepted" && grep -q atmosphera-i18n.kdl "$3"', "sh", InputMethodBinds.i18nFile, Settings.configDir, NiriSessionInit.sessionConfig], function (included) {
        root.finish(root.check(included, "the kept legacy file is not included: " + error) && refused);
      });
    });
  }

  function migrationUnapplied(reason) {
    InputMethodBinds.importLegacyI18n(function (added, error) {
      const retired = root.check(added === 2 && !error, "the finished removal was not reported: " + added + " " + error);
      root.finish(root.check(Logger.warnings.some(text => text.includes(reason)), "the unapplied config was not reported: " + Logger.warnings) && retired);
    });
  }

  Component {
    id: commandFactory
    Process {}
  }

  function waitFor(predicate, callback) {
    observe.predicate = predicate;
    observe.callback = callback;
    observe.start();
  }

  Timer {
    id: observe
    property var predicate
    property var callback
    interval: 10
    repeat: true
    onTriggered: {
      if (!predicate())
        return;
      stop();
      callback();
    }
  }

  Component.onCompleted: {
    const mode = Quickshell.env("SESSION_PROBE_MODE");
    if (mode === "handoff")
      root.handoff();
    else if (mode === "migration")
      root.migration();
    else if (mode === "migration-not-started")
      root.migrationNotStarted();
    else if (mode === "migration-unapplied")
      root.migrationUnapplied("not applied yet");
    else if (mode === "migration-reinstated")
      root.migrationUnapplied("still includes the removed atmosphera-i18n.kdl");
    else if (mode === "migration-race")
      root.migrationRace();
    else
      Qt.callLater(function () {
        root.finish(root.check(SessionHelpers.supported === (mode === "supported"), "Mango support mismatch"));
      });
  }
}
