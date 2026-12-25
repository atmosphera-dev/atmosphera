import QtQuick
import QtTest
import "../../../Services/Plugins/PluginOperationReporter.js" as Reporter
import "../../../Services/Plugins/PluginStoreOutcome.js" as Store

TestCase {
  name: "PluginStoreOutcomes"

  function processResult(stdout, exitCode = 0, exitStatus = 0, stderr = "") {
    return {
      stdout,
      stderr,
      exitCode,
      exitStatus,
      error: "process diagnostic"
    };
  }

  function test_classifyProcessResult() {
    const success = {
      v: 1,
      ok: true,
      code: "ok",
      phase: "catalog",
      detail: "warning",
      value: {
        plugins: []
      }
    };
    const failure = {
      v: 1,
      ok: false,
      code: "source-stalled",
      phase: "acquire",
      detail: "diagnostic sentinel"
    };
    compare(Store.classifyProcessResult("catalog", processResult(JSON.stringify(success))), success);
    compare(Store.classifyProcessResult("stage", processResult(JSON.stringify(failure), 1)), failure);
    compare(Store.classifyProcessResult("stage", processResult("", null, null)).code, "worker-launch");
    compare(Store.classifyProcessResult("stage", processResult("", 11, 1)).code, "worker-crash");
    compare(Store.classifyProcessResult("stage", processResult("", 2)).code, "worker-crash");
    compare(Store.classifyProcessResult("stage", processResult("{", 0)).code, "protocol-malformed");
    compare(Store.classifyProcessResult("stage", processResult("{}", 1)).code, "protocol-malformed");
    compare(Store.classifyProcessResult("stage", processResult(JSON.stringify(failure))).code, "protocol-malformed");
    compare(Store.classifyProcessResult("stage", processResult(JSON.stringify(Object.assign({}, failure, {
                                                                                              phase: "remove"
                                                                                            })), 1)).code, "protocol-malformed");
    compare(Store.classifyProcessResult("stage", processResult(JSON.stringify(Object.assign({}, failure, {
                                                                                              code: "custom"
                                                                                            })), 1)).code, "protocol-unknown");
    compare(Store.classifyProcessResult("stage", processResult(JSON.stringify(Object.assign({}, failure, {
                                                                                              v: 2
                                                                                            })), 1)).code, "protocol-unknown");
    compare(Store.classifyProcessResult("catalog", processResult(JSON.stringify(Object.assign({}, success, {
                                                                                                value: null
                                                                                              })))).code, "protocol-malformed");
  }

  function test_outcomeMessage() {
    compare(Reporter.outcomeMessage("source-stalled"), "panels.plugins.store-source-stalled");
    compare(Reporter.outcomeMessage("toString"), "panels.plugins.store-internal");
    compare(Reporter.outcomeMessage("ok"), "");
  }

  function test_validValue() {
    for (const action of ["install-keys", "protected-migration-keys"]) {
      verify(Store.validValue(action, ["aa123b:legacy", "flat"]));
      verify(!Store.validValue(action, ["bad/key"]));
      verify(!Store.validValue(action, {}));
    }
    verify(Store.validValue("migrate-wallpapers", {
                              retired: ["aa123b:legacy"],
                              preserved: [],
                              settings: [[["wallpaper", "source"], "local-disk"]],
                              localDiskSeeded: false
                            }));
    verify(!Store.validValue("migrate-wallpapers", {
                               retired: [],
                               preserved: [],
                               settings: [["bad-path", "ignored"]]
                             }));
    verify(!Store.validValue("migrate-wallpapers", {
                               retired: [],
                               preserved: [],
                               settings: [],
                               localDiskSeeded: "yes"
                             }));
    verify(Store.validValue("ensure-data", null));
    verify(!Store.validValue("ensure-data", {}));
    verify(Store.validValue("seed", null));
    verify(Store.validValue("capture-hold", null));
    verify(!Store.validValue("stage", null));
    verify(!Store.validValue("catalog", []));
    verify(Store.validValue("stage", {
                              id: "example",
                              version: "1.0.0"
                            }));
    verify(!Store.validValue("stage", {}));
    verify(Store.validValue("read", {
                              manifest: null,
                              previous: null
                            }));
    verify(!Store.validValue("activate", {}));
    verify(!Store.validValue("rollback", {
                               manifest: null,
                               previous: null
                             }));
    verify(Store.validValue("activate", {
                              manifest: {
                                id: "example",
                                version: "1.0.0"
                              },
                              previous: null
                            }));
    verify(Store.validValue("catalog", {
                              plugins: [
                                {
                                  id: "example",
                                  version: "1.0.0"
                                }
                              ]
                            }));
    verify(!Store.validValue("catalog", {
                               plugins: [
                                 {
                                   id: "bad/id",
                                   version: "1.0.0"
                                 }
                               ]
                             }));
    verify(!Store.validValue("catalog", {
                               plugins: [
                                 {
                                   id: "example",
                                   version: 1
                                 }
                               ]
                             }));
    verify(!Store.validValue("catalog", {
                               plugins: [
                                 {
                                   id: "example",
                                   version: "1"
                                 },
                                 {
                                   id: "example",
                                   version: "1"
                                 }
                               ]
                             }));
  }

  function test_snapshotReceipts() {
    const git = {
      kind: "git",
      url: "https://example.invalid/repo",
      commit: "a".repeat(40)
    };
    const local = {
      kind: "local",
      path: "/literal/path"
    };
    for (const action of ["resolve"]) {
      const receipt = {
        v: 1,
        ok: true,
        code: "ok",
        phase: action,
        detail: "",
        value: git
      };
      compare(Store.classifyProcessResult(action, processResult(JSON.stringify(receipt))), receipt);
      receipt.value = local;
      compare(Store.classifyProcessResult(action, processResult(JSON.stringify(receipt))), receipt);
      for (const invalid of [null,
                             {
                               kind: "local",
                               path: "relative"
                             },
                             Object.assign({}, git, {
                                             commit: "1234"
                                           }), Object.assign({}, git, {
                                                               extra: true
                                                             })]) {
        receipt.value = invalid;
        compare(Store.classifyProcessResult(action, processResult(JSON.stringify(receipt))).code, "protocol-malformed");
      }
      const failure = {
        v: 1,
        ok: false,
        code: "source-cache",
        phase: "acquire",
        detail: "cache diagnostic"
      };
      compare(Store.classifyProcessResult(action, processResult(JSON.stringify(failure), 1)), failure);
    }
    const stage = {
      v: 1,
      ok: true,
      code: "ok",
      phase: "stage",
      detail: "",
      value: {
        id: "test",
        version: "1.0.0"
      }
    };
    const batch = {
      v: 1,
      ok: true,
      code: "ok",
      phase: "stage-source",
      detail: "",
      value: {
        snapshot: local,
        rows: [
          {
            key: "test",
            outcome: stage
          }
        ]
      }
    };
    const args = [JSON.stringify(local), "test"];
    compare(Store.classifyProcessResult("stage-source", processResult(JSON.stringify(batch)), args), batch);
    compare(Store.classifyProcessResult("stage-source", processResult(JSON.stringify(batch)), [JSON.stringify(git), "test"]).code, "protocol-malformed");
    batch.value.rows[0].key = "wrong";
    compare(Store.classifyProcessResult("stage-source", processResult(JSON.stringify(batch)), args).code, "protocol-malformed");
    batch.value.rows[0].key = "test";
    stage.value = {};
    compare(Store.classifyProcessResult("stage-source", processResult(JSON.stringify(batch)), args).code, "protocol-malformed");
  }

  function test_replacementOutcome() {
    compare(Reporter.replacementOutcome({
                                          status: "completed"
                                        }, "load").code, "ok");
    compare(Reporter.replacementOutcome({
                                          status: "unchanged"
                                        }, "load").code, "unchanged");
    compare(Reporter.replacementOutcome({
                                          status: "cancelled"
                                        }, "presentations").code, "cancelled");
    compare(Reporter.replacementOutcome({
                                          status: "failed",
                                          error: {
                                            code: "plugin-replacement-in-progress"
                                          }
                                        }, "admission").code, "busy");
    compare(Reporter.replacementOutcome({
                                          status: "failed",
                                          error: {
                                            code: "plugin-components"
                                          }
                                        }, "load").code, "runtime");
    compare(Reporter.replacementOutcome({
                                          status: "failed",
                                          error: {
                                            code: "toString"
                                          }
                                        }, "load").code, "runtime");
    const outcome = {
      ok: false,
      code: "filesystem",
      phase: "activate",
      detail: "sentinel"
    };
    compare(Reporter.replacementOutcome({
                                          status: "failed",
                                          outcome
                                        }, "load"), outcome);
  }

  function test_presentation() {
    compare(Reporter.presentation({
                                    code: "filesystem",
                                    detail: "sentinel"
                                  }), {
              messageKey: "panels.plugins.store-filesystem",
              params: {}
            });
    compare(Reporter.presentation({
                                    code: "incompatible-atmosphera",
                                    plugin: "Example",
                                    version: "1.2.3",
                                    detail: "sentinel"
                                  }), {
              messageKey: "panels.plugins.store-incompatible-atmosphera",
              params: {
                plugin: "Example",
                version: "1.2.3"
              }
            });
  }

  function test_publicResult() {
    const presentation = Reporter.presentation({
                                                 code: "filesystem",
                                                 detail: "diagnostic-sentinel"
                                               });
    compare(Reporter.publicResult("failed", presentation), {
              status: "failed",
              presentation
            });
  }

  function test_redactDetail() {
    const detail = "git https://alex:secret@example.invalid/proj?token=secret\nAuthorization: Bearer KEY\r\u001b[31m";
    const redacted = Reporter.redactDetail(detail);
    verify(!/alex|secret|KEY|[\r\n\u001b]/.test(redacted));
    verify(redacted.includes("example.invalid/proj"));
    const quoted = 'https://example.invalid/repo?access_token="query-sentinel with spaces"&value=tail-sentinel';
    compare(Reporter.redactDetail(quoted), "https://example.invalid/repo?[redacted]");
    const apostrophe = "https://alice:auth-sentinel@example.invalid/team's-repo?access_token=query-sentinel#fragment-sentinel";
    compare(Reporter.redactDetail(apostrophe), "https://[redacted]@example.invalid/team's-repo?[redacted]");
    verify(Reporter.redactDetail("x".repeat(8192)).length < 8192);
  }

  function test_eviction_warning_is_typed_and_logged_once() {
    const warning = {
      v: 1,
      ok: false,
      code: "source-cache",
      phase: "evict",
      detail: "Permission denied; token=private"
    };
    const receipt = {
      v: 1,
      ok: true,
      code: "ok",
      phase: "resolve",
      detail: "",
      value: {
        kind: "local",
        path: "/fixture"
      },
      warning
    };
    const child = {
      exitStatus: 0,
      exitCode: 0,
      stderr: "",
      stdout: JSON.stringify(receipt)
    };
    const outcome = Store.classifyProcessResult("resolve", child);
    verify(outcome.ok);
    const lines = [];
    const report = Reporter.begin("resolve", "fixture", (level, text) => lines.push({
                                                                                      level,
                                                                                      text
                                                                                    }));
    report.outcomes.push(outcome);
    compare(Reporter.report(report, outcome).messageKey, "");
    compare(lines.length, 2);
    compare(lines[1].level, "warning");
    compare(lines[1].text.split("evict/source-cache:").length, 2);
    verify(!lines[1].text.includes("private"));
    warning.code = "ok";
    child.stdout = JSON.stringify(receipt);
    compare(Store.classifyProcessResult("resolve", child).code, "protocol-malformed");
  }

  function test_report() {
    const entries = [];
    function log(level, text) {
      entries.push({
                     level,
                     text
                   });
    }
    const operation = Reporter.begin("update", "123456:example", log);
    const outcome = {
      ok: false,
      phase: "acquire",
      code: "source-stalled",
      detail: "diagnostic sentinel"
    };
    const message = Reporter.report(operation, outcome);
    compare(message, {
              messageKey: "panels.plugins.store-source-stalled",
              params: {}
            });
    verify(!JSON.stringify(message).includes("diagnostic sentinel"));
    compare(entries.length, 2);
    compare(entries[0].level, "info");
    compare(entries[1].level, "error");
    verify(entries[0].text.includes("id=" + operation.id));
    verify(entries[1].text.includes("id=" + operation.id));
    verify(entries[1].text.includes("diagnostic sentinel"));
    Reporter.report(operation, outcome);
    compare(entries.length, 2);

    const recovery = Reporter.begin("update", "example", log);
    recovery.outcomes.push(outcome);
    const recovered = Reporter.report(recovery, {
                                        ok: true,
                                        phase: "complete",
                                        code: "ok",
                                        detail: ""
                                      });
    compare(recovered, {
              messageKey: "",
              params: {}
            });
    compare(entries.length, 4);
    compare(entries[3].level, "warning");
    verify(entries[3].text.includes("source-stalled: diagnostic sentinel"));
  }

  function test_batchSummary() {
    compare(Reporter.batchSummary([]), {
              updated: 0,
              failed: 0,
              unchanged: 0
            });
    compare(Reporter.batchSummary(["completed", "cancelled", "failed", "completed", "unchanged"]), {
              updated: 2,
              failed: 1,
              unchanged: 2
            });
  }
}
