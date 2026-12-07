import QtQuick
import Quickshell
import "../../../Helpers/AsyncLease.js" as AsyncLease

Scope {
  id: root

  function expect(actual, expected) {
    if (JSON.stringify(actual) !== JSON.stringify(expected))
      throw new Error("Expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual));
  }

  function fake(provisional = false) {
    const calls = [];
    const starts = [];
    const stops = [];
    const lease = AsyncLease.create({
                                      acquire: function acquire(ticket, endpoint, spec, settle) {
                                        calls.push(["start", endpoint.key, spec.key]);
                                        starts.push({
                                                      ticket,
                                                      settle
                                                    });
                                        if (provisional)
                                          return function withdraw() {
                                            calls.push(["withdraw", ticket]);
                                          };
                                      },
                                      release: function release(ticket, endpoint, token, settle) {
                                        calls.push(["stop", endpoint.key, token]);
                                        stops.push(settle);
                                      }
                                    });
    lease.setEndpoint({
                        key: ":old"
                      });
    return {
      lease,
      calls,
      starts,
      stops
    };
  }

  function lateCookie() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setWanted(null);
    expect(f.lease.state().phase, "pending");
    f.starts[0].settle("held", 0);
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 0]]);
    expect(f.lease.state().phase, "releasing");
    f.stops[0]("gone");
    expect(f.lease.state().phase, "idle");
  }

  function normalCookie() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.starts[0].settle("held", 4);
    expect(f.lease.state().phase, "held");
    f.lease.setWanted({
                        key: "A"
                      });
    expect(f.calls, [["start", ":old", "A"]]);
    f.lease.setWanted(null);
    f.starts[0].settle("held", 4);
    f.lease.setWanted(null);
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 4]]);
    f.stops[0]("gone");
    expect(f.lease.state().phase, "idle");
  }

  function serializedFlap() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setWanted(null);
    f.lease.setWanted({
                        key: "B"
                      });
    f.lease.setWanted({
                        key: "B"
                      });
    expect(f.calls, [["start", ":old", "A"]]);
    f.starts[0].settle("held", 10);
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 10]]);
    f.stops[0]("gone");
    expect(f.calls[2], ["start", ":old", "B"]);
    f.starts[1].settle("held", 11);
    f.lease.setWanted(null);
    f.stops[0]("gone");
    expect(f.lease.state().phase, "releasing");
    f.stops[1]("gone");
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 10], ["start", ":old", "B"], ["stop", ":old", 11]]);
    expect(f.lease.state().phase, "idle");
  }

  function flapRevokedAgain() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setWanted(null);
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setWanted(null);
    f.starts[0].settle("held", 10);
    f.stops[0]("gone");
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 10]]);
    expect(f.lease.state().phase, "idle");
  }

  function handoffAndReleaseFailure() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setEndpoint({
                          key: ":new"
                        });
    f.starts[0].settle("held", 12);
    expect(f.calls[1], ["stop", ":old", 12]);
    f.stops[0]("unknown", "wire error");
    expect([f.lease.state().phase, f.lease.state().error], ["uncertain", "wire error"]);
    expect(f.calls.length, 2);
    f.lease.resourceGone(f.starts[0].ticket + 1, "unrelated peer");
    expect(f.calls.length, 2);
    f.lease.resourceGone(f.starts[0].ticket, "old peer disconnected");
    expect(f.calls[2], ["start", ":new", "A"]);
  }

  function acquisitionTimeout() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.starts[0].settle("unknown", "reply timed out");
    f.lease.setWanted(null);
    f.lease.retire();
    expect([f.lease.state().phase, f.lease.state().wanted, f.lease.state().error], ["uncertain", false, "reply timed out"]);
    expect(f.calls, [["start", ":old", "A"]]);
    f.lease.resourceGone(f.starts[0].ticket, "sender disconnected");
    expect(f.lease.state().phase, "retired");
  }

  function drainOnRetire() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.retire();
    f.lease.setWanted({
                        key: "B"
                      });
    f.starts[0].settle("held", 15);
    expect(f.lease.state().phase, "releasing");
    f.stops[0]("gone");
    expect(f.lease.state().phase, "retired");
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 15]]);
  }

  function retireHeldOnce() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.starts[0].settle("held", 15);
    f.lease.retire();
    f.lease.retire();
    expect(f.lease.state().phase, "releasing");
    expect(f.calls, [["start", ":old", "A"], ["stop", ":old", 15]]);
    f.stops[0]("gone");
    expect(f.lease.state().phase, "retired");
  }

  function withdrawBeforeDispatch() {
    const f = fake(true);
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setWanted(null);
    f.lease.setWanted(null);
    const ticket = f.starts[0].ticket;
    expect(f.calls, [["start", ":old", "A"], ["withdraw", ticket]]);
    f.starts[0].settle("gone");
    expect(f.lease.state().phase, "idle");
    expect(f.stops.length, 0);
  }

  function lateChildThenReplacement() {
    const f = fake(true);
    f.lease.setWanted({
                        key: "A"
                      });
    f.lease.setEndpoint(null); // e.g. native inhibition is now available
    f.lease.setEndpoint({
                          key: ":new"
                        });
    f.lease.setWanted({
                        key: "B"
                      });
    const child = {
      pid: 42
    };
    const ticket = f.starts[0].ticket;
    f.starts[0].settle("held", child);
    expect(f.calls, [["start", ":old", "A"], ["withdraw", ticket], ["stop", ":old", child]]);
    f.lease.resourceGone(ticket, "exact child reaped");
    expect(f.calls[3], ["start", ":new", "B"]);
    f.lease.resourceGone(ticket, "duplicate old exit");
    expect([f.lease.state().wanted, f.lease.state().phase], [true, "pending"]);
  }

  function currentFailureLeavesDemand() {
    const f = fake();
    f.lease.setWanted({
                        key: "A"
                      });
    f.starts[0].settle("held", 2);
    f.lease.resourceGone(f.starts[0].ticket, "unexpected exit");
    expect([f.calls.length, f.lease.state().wanted, f.lease.state().error], [1, true, "unexpected exit"]);
    f.lease.setWanted({
                        key: "A"
                      });
    expect(f.calls.length, 1);
    f.lease.retry();
    expect(f.calls[1], ["start", ":old", "A"]);
    f.starts[1].settle("gone", "definitive refusal");
    expect([f.lease.state().phase, f.lease.state().error], ["idle", "definitive refusal"]);
  }

  function synchronousCompletion() {
    const events = [];
    const lease = AsyncLease.create({
                                      acquire: function acquire(ticket, endpoint, spec, settle) {
                                        events.push(lease.state().phase);
                                        lease.setWanted(null);
                                        settle("held", 30);
                                      },
                                      release: function release(ticket, endpoint, token, settle) {
                                        events.push([lease.state().phase, token]);
                                        lease.setWanted({
                                                          key: "new"
                                                        });
                                        lease.retire();
                                        settle("gone");
                                      }
                                    });
    lease.setEndpoint({
                        key: ":old"
                      });
    lease.setWanted({
                      key: "A"
                    });
    expect(events, ["pending", ["releasing", 30]]);
    expect(lease.state().phase, "retired");
  }

  function run() {
    const cases = [lateCookie, normalCookie, serializedFlap, flapRevokedAgain, handoffAndReleaseFailure, acquisitionTimeout, drainOnRetire, retireHeldOnce, withdrawBeforeDispatch, lateChildThenReplacement, currentFailureLeavesDemand, synchronousCompletion];
    let failures = 0;
    for (const test of cases) {
      try {
        test();
        console.info("AsyncLease PASS", test.name);
      } catch (error) {
        failures++;
        console.error("AsyncLease FAIL", test.name, error);
      }
    }
    console.info(`AsyncLease ${cases.length - failures}/${cases.length}`);
    Qt.exit(failures ? 1 : 0);
  }

  Component.onCompleted: Qt.callLater(root.run)
}
