import QtQuick
import "../../../Services/Plugins/PluginLoadReceipt.js" as Receipt
import "../../../Services/Plugins/PluginSurface.js" as Surface

QtObject {
  function runReleaseOrder(host, rendered, check, duringAcknowledgement) {
    const item = rendered(host);
    const events = [];
    function acknowledge() {
      events.push("acknowledged");
      check(rendered(host) === item && item !== null, "release unit: host acknowledgement precedes serving teardown");
      duringAcknowledgement();
      host.release();
    }
    host.releaseAcknowledged.connect(acknowledge);
    host.release();
    host.releaseAcknowledged.disconnect(acknowledge);
    check(events.join(",") === "acknowledged" && !rendered(host), "release unit: teardown follows exactly one acknowledgement");
    events.push("teardown");
    return function folderSafe() {
      events.push("folder-safe");
      check(events.join(",") === "acknowledged,teardown,folder-safe", "release unit: folder-safe callback follows teardown");
    };
  }

  function run(check) {
    check(Surface.validPaths("/a %?#", "Parts/Sun.qml") && !Surface.validPaths("/a", "../Sun.qml") && !Surface.validPaths("/a", "/Sun.qml"), "lexical admission unit");
    check(Surface.entryUrl("/a %?#", "Parts/Sun.qml") === "file:///a%20%25%3F%23/Parts/Sun.qml", "URL encoding unit");
    const errors = Receipt.diagnostics("file:///a%20%25%3F%23/Parts/Sun.qml:3:5: Unknown property\nMissing required property", "/a %?#", "Entry.qml");
    check(errors.length === 2 && errors[0].relativeFile === "Parts/Sun.qml" && errors[0].line === 3 && errors[0].column === 5 && errors[1].relativeFile === "Entry.qml" && errors[1].line === undefined, "diagnostics unit");
    const entries = Receipt.notAttemptedEntries({
                                                  entryPoints: {
                                                    main: "Main.qml",
                                                    panel: "Entry.qml"
                                                  }
                                                });
    const loaded = Receipt.withEntry(entries, Receipt.entry("panel", "Entry.qml", "create", "instantiated"));
    check(entries[1].status === "not-attempted" && loaded[0].status === "not-attempted" && loaded[1].phase === "create", "entry reduction unit");
    let current = false;
    let calls = 0;
    const callback = Surface.guardedCallback(function fire() {
      ++calls;
    }, function isCurrent() {
      return current;
    });
    callback();
    current = true;
    callback();
    callback();
    check(calls === 1, "guarded callback unit");
  }
}
