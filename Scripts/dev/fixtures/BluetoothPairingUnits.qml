import QtQuick
import Quickshell
import "../../../Helpers/BluetoothPairing.js" as Pairing
import "../../../Helpers/ViewportGeometry.js" as Viewport

ShellRoot {
  function same(name, actual, expected) {
    if (JSON.stringify(actual) !== JSON.stringify(expected))
      throw new Error(`${name}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }

  function checkParsing() {
    same("complete prompt", Pairing.parsePrompt('PROMPT {"id": 3, "kind": "confirm", "code": "012345"}', "Keyboard"), {
           id: 3,
           kind: "confirm",
           code: "012345",
           entered: 0,
           service: "",
           deviceName: "Keyboard"
         });
    for (const line of ["PROMPT", "PROMPT {", "PROMPT null", 'PROMPT {"id": "3", "kind": "pin"}', 'PROMPT {"id": 3, "kind": "other"}', '[pair] {"id": 3, "kind": "pin"}'])
      same(line, Pairing.parsePrompt(line, ""), null);
    same("prompt lines", ["PROMPT {", "PROMPT_CLEARED 1", "[pair] PROMPT"].map(Pairing.isPromptLine), [true, true, false]);
  }

  function checkAttempts() {
    const shown = Pairing.parsePrompt('PROMPT {"id": 3, "kind": "pin"}', "");
    const other = 'PROMPT {"id": 4, "kind": "pin"}';
    same("attempts", [[1, 1], [1, 2], [0, 0], [1, 0]].map(pair => Pairing.isCurrentAttempt(...pair)), [true, false, false, false]);
    same("current attempt", Pairing.nextPrompt(shown, other, 2, 2, "").id, 4);
    same("replaced attempt", Pairing.nextPrompt(shown, other, 1, 2, "").id, 3);
    same("cleared", Pairing.nextPrompt(shown, "PROMPT_CLEARED 3", 2, 2, ""), null);
    same("cleared by a replaced attempt", Pairing.nextPrompt(shown, "PROMPT_CLEARED 3", 1, 2, "").id, 3);
    same("cleared another ID", Pairing.nextPrompt(shown, "PROMPT_CLEARED 33", 2, 2, "").id, 3);
    same("broken line", Pairing.nextPrompt(shown, "PROMPT {", 2, 2, "").id, 3);
    same("cleared with no prompt", Pairing.nextPrompt(null, "PROMPT_CLEARED 3", 2, 2, ""), null);
  }

  function checkAnswers() {
    const prompt = kind => Pairing.parsePrompt(`PROMPT {"id": 3, "kind": "${kind}"}`, "");
    same("PIN", Pairing.answerLine(prompt("pin"), 3, true, "0123"), '{"id":3,"accept":true,"value":"0123"}\n');
    same("consent", Pairing.answerLine(prompt("service"), 3, true, "0123"), '{"id":3,"accept":true}\n');
    same("rejection", Pairing.answerLine(prompt("confirm"), 3, false, ""), '{"id":3,"accept":false}\n');
    same("another ID", Pairing.answerLine(prompt("confirm"), 2, true, ""), "");
    same("display", Pairing.answerLine(prompt("display"), 3, true, ""), "");
    same("no prompt", Pairing.answerLine(null, 0, true, ""), "");
    same("takes a code", ["pin", "passkey", "confirm", "display"].map(kind => Pairing.takesCode(prompt(kind))), [true, true, false, false]);
    same("asks consent", ["confirm", "authorize", "service", "display", "pin"].map(kind => Pairing.asksConsent(prompt(kind))), [true, true, true, false, false]);
  }

  function checkDevices() {
    const records = {
      A: true
    };
    same("added", Pairing.withDevice(records, "B", true), {
           A: true,
           B: true
         });
    same("removed", Pairing.withDevice(records, "A", false), {});
    same("the given records stay", records, {
           A: true
         });
    same("nothing to change", [["A", true], ["B", false], ["", true]].map(change => Pairing.withDevice(records, ...change) === records), [true, true, true]);
  }

  function checkPlacement() {
    same("whole item in view", Viewport.centeredInView(100, 400, 0, 400), 150);
    same("scrolled to the end", Viewport.centeredInView(100, 1000, 600, 400), 750);
    same("item starts below the top", Viewport.centeredInView(100, 1000, -200, 400), 50);
    same("too little of the item in view", Viewport.centeredInView(100, 1000, 980, 400), 900);
    same("item shorter than the extent", Viewport.centeredInView(100, 60, 0, 400), -20);
    same("whole pixels", [Viewport.centeredInView(101, 400, 0, 400), Viewport.centeredInView(101, 60, 0, 400)], [150, -20]);
  }

  function checkServices() {
    same("known", Pairing.serviceName("0000110B-0000-1000-8000-00805f9b34fb"), "Audio Sink");
    same("unknown", Pairing.serviceName("0000ffff-0000-1000-8000-00805f9b34fb"), "0000ffff-0000-1000-8000-00805f9b34fb");
    same("vendor", Pairing.serviceName("0000110b-dead-beef-8000-00805f9b34fb"), "0000110b-dead-beef-8000-00805f9b34fb");
  }

  Component.onCompleted: {
    try {
      checkParsing();
      checkAttempts();
      checkAnswers();
      checkDevices();
      checkPlacement();
      checkServices();
      console.info("BLUETOOTH_PAIRING_UNITS: PASS");
    } catch (error) {
      console.error(error.stack, String(error));
    }
    Qt.callLater(Qt.quit);
  }
}
