import QtQuick
import QtTest
import "../../../Helpers/LockerEvents.js" as Events

TestCase {
  name: "LockerEvents"

  function test_restart_backoff_remains_bounded() {
    compare(Events.restartDelay(1), 250);
    compare(Events.restartDelay(2), 500);
    compare(Events.restartDelay(6), 8000);
    compare(Events.restartDelay(20), 8000);
  }

  function test_begin_receipt_resolves_exact_attempt() {
    const pending = {
      attempt: "123:1",
      previousGeneration: "old"
    };
    verify(!Events.committedBegin(pending, null));
    verify(!Events.committedBegin(pending, {
                                    beginAttempt: pending.attempt,
                                    generation: "old"
                                  }));
    verify(!Events.committedBegin(pending, {
                                    beginAttempt: "123:2",
                                    generation: "other"
                                  }));
    verify(Events.committedBegin(pending, {
                                   beginAttempt: pending.attempt,
                                   generation: "new",
                                   phase: "starting"
                                 }));
    verify(Events.committedBegin(pending, {
                                   beginAttempt: pending.attempt,
                                   generation: "new",
                                   phase: "settled"
                                 }));
  }

  function makeView(now) {
    return {
      descriptor: {
        generation: "one",
        phase: "starting",
        requestedAt: 10,
        emergencyAt: 13,
        deadline: 40,
        units: {}
      },
      units: {},
      now: now
    };
  }

  function test_decode() {
    compare(Events.decode("{}", "one"), null);
    compare(Events.decode("!", "one"), null);
    const view = makeView(10);
    const line = JSON.stringify({
                                  event: "snapshot",
                                  generation: "one",
                                  value: view
                                });
    compare(Events.decode(line, "two"), null);
    compare(Events.decode(line, "one").value, view);
    compare(Events.decode('{"event":"closing","generation":"one"}', "one").event, "closing");
  }

  function test_barrier_and_time_order() {
    compare(Events.merge(makeView(12), {
                           value: makeView(11),
                           sync: 3
                         }, 3), null);
    compare(Events.merge(makeView(12), {
                           value: makeView(13),
                           sync: 2
                         }, 3), null);
    compare(Events.merge(makeView(12), {
                           value: makeView(13),
                           sync: null
                         }, 3), null);
    compare(Events.merge(makeView(12), {
                           value: makeView(13),
                           sync: 3
                         }, 3).now, 13);
    compare(Events.merge(makeView(12), {
                           value: makeView(13),
                           sync: null
                         }, 0).now, 13);
  }

  function test_oneshot_deadlines() {
    compare(Events.nextDeadline(makeView(10)), 13);
    compare(Events.nextDeadline(makeView(13)), 40);
    compare(Events.nextDeadline(makeView(40)), 0);
    const view = makeView(41);
    view.descriptor.units.unlockhook = {
      startedAt: 40
    };
    compare(Events.nextDeadline(view), 45);
    view.descriptor.phase = "settled";
    compare(Events.nextDeadline(view), 0);
  }
}
