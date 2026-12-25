import QtQuick
import QtTest
import "../../../Helpers/RfkillQueue.js" as RfkillQueue

TestCase {
  name: "RfkillQueue"

  // Each request is written as [radio, blocked, caller].
  function line(...requests) {
    return requests.reduce((waiting, request) => RfkillQueue.add(waiting, {
                                                                   radio: request[0],
                                                                   blocked: request[1],
                                                                   callers: [request[2]]
                                                                 }), []).map(entry => [entry.radio, entry.blocked, entry.callers.join()]);
  }

  function test_line_data() {
    return [
          {
            tag: "the newer one replaces the same radio",
            asked: [["bluetooth", false, "a"], ["bluetooth", true, "b"]],
            waiting: [["bluetooth", true, "b"]]
          },
          {
            tag: "all replaces one radio",
            asked: [["bluetooth", false, "a"], ["all", true, "b"]],
            waiting: [["all", true, "b"]]
          },
          {
            tag: "one radio waits behind all",
            asked: [["all", true, "a"], ["bluetooth", false, "b"]],
            waiting: [["all", true, "a"], ["bluetooth", false, "b"]]
          },
          {
            tag: "all replaces everything before it",
            asked: [["all", true, "a"], ["bluetooth", false, "b"], ["all", true, "c"]],
            waiting: [["all", true, "a,c"]]
          },
          {
            tag: "a replaced caller that asked for the same is kept",
            asked: [["bluetooth", false, "a"], ["all", false, "b"]],
            waiting: [["all", false, "a,b"]]
          }
        ];
  }

  function ask(blocked, wanted) {
    return {
      radio: "bluetooth",
      blocked: blocked,
      callers: [
        {
          wanted: () => wanted
        }
      ]
    };
  }

  function test_asked() {
    const all = blocked => ({
      radio: "all",
      blocked: blocked
    });
    compare(RfkillQueue.asked([], "all"), null);
    compare(RfkillQueue.asked([ask(true, true)], "all"), null);
    compare(RfkillQueue.asked([all(true)], "all"), true);
    compare(RfkillQueue.asked([all(true), ask(false, true)], "all"), true);
    compare(RfkillQueue.asked([all(true), all(false)], "all"), false);
  }

  function test_nobody_wants_it() {
    const kept = ask(true, true);
    compare(RfkillQueue.next([]).request, null);
    compare(RfkillQueue.next([ask(false, false)]).request, null);
    verify(RfkillQueue.next([ask(false, false), kept]).request === kept);
    compare(RfkillQueue.next([kept, ask(false, false)]).waiting.length, 1);
  }

  function test_one_caller_is_enough() {
    const waiting = RfkillQueue.add([ask(false, true)], ask(false, false));
    compare(waiting.length, 1);
    verify(RfkillQueue.next(waiting).request !== null);
  }

  function test_line(row) {
    compare(line(...row.asked), row.waiting);
  }
}
