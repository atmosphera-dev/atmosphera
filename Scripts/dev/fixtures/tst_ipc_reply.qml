import QtQuick
import QtTest
import "../../../Helpers/IpcReply.js" as Reply

TestCase {
  name: "IpcReply"

  function test_success() {
    for (const reason of ["", null, undefined])
      compare(Reply.result(reason), "ok");
  }

  function test_refusal_is_one_line() {
    compare(Reply.result("no app 'x'"), "error: no app 'x'");
    compare(Reply.result("no app 'Caf\u00e9 \u65e5\u672c'"), "error: no app 'Caf\u00e9 \u65e5\u672c'");
    for (const part of ["\n", "\r\n", "\r", "\t", "\u0000", "\u001b", "\u007f", "\u0085", "\u2028", "\u2029", "\n\n\r"])
      compare(Reply.result("no app 'x" + part + "y'" + part), "error: no app 'x y' ", JSON.stringify(part));
  }
}
