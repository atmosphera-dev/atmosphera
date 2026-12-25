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

  function checkRefusals() {
    const records = {
      "X/A": true
    };
    same("added", Pairing.withConsent(records, "X", "B", true), {
           "X/A": true,
           "X/B": true
         });
    same("removed", Pairing.withConsent(records, "X", "A", false), {});
    same("the given records stay", records, {
           "X/A": true
         });
    same("nothing to change", [["X", "A", true], ["X", "B", false], ["Y", "A", false], ["X", "", true], ["", "A", false]].map(change => Pairing.withConsent(records, ...change) === records), [true, true, true, true, true]);
    const withheld = (saved, pairs) => pairs.map(pair => Pairing.isWithheld(saved, ...pair));
    same("one adapter only", withheld(records, [["X", "A"], ["Y", "A"], ["X", "B"]]), [true, false, false]);
    same("unknown adapter", withheld({}, [["", "A"]]), [true]);
  }

  // Versions before this one saved the device alone.
  function checkSavedRefusals() {
    const saved = {
      A: true
    };
    const pairs = [["X", "A"], ["Y", "A"]];
    const withheld = records => pairs.map(pair => Pairing.isWithheld(records, ...pair));
    same("counts on every adapter", withheld(saved), [true, true]);
    const allowed = Pairing.withConsent(saved, "X", "A", false);
    same("allowed on one adapter", withheld(allowed), [false, true]);
    same("allowed again", Pairing.withConsent(allowed, "X", "A", false) === allowed, true);
    same("refused again", withheld(Pairing.withConsent(allowed, "X", "A", true)), [true, true]);
    same("refused on an unknown adapter", withheld(Pairing.withConsent({}, "", "A", true)), [true, true]);
    const other = Pairing.withConsent(allowed, "X", "BA", true);
    same("ends what was allowed before", Pairing.withConsent(Object.assign({
                                                                             "X/BA": false
                                                                           }, allowed), "", "A", true), {
           "X/BA": false,
           A: true
         });
    same("keeps other devices", Pairing.withConsent(other, "", "A", true)["X/BA"], true);
  }

  function checkConsent() {
    same("needs an answer", ["pin", "passkey", "confirm", "authorize", "service", "display"].map(kind => Pairing.needsAnswer({
                                                                                                                               kind: kind
                                                                                                                             })), [true, true, true, true, true, false]);
  }

  function checkTargets() {
    const target = (path, device) => ({
      path: path,
      device: device
    });
    const first = target("/org/bluez/hci0/dev_A", "A");
    same("same device", [first, target("/org/bluez/hci0/dev_A", "A"), target("/org/bluez/hci1/dev_A", "A"), null].map(other => Pairing.isSameDevice(first, other)), [true, true, false, false]);
    same("on the adapter", [[first.path, "/org/bluez/hci0"], ["/org/bluez/hci01/dev_A", "/org/bluez/hci0"], [first.path, ""], ["", "/org/bluez/hci0"]].map(paths => Pairing.isOnAdapter(...paths)), [true, false, false, false]);
  }

  function checkSavedFile() {
    same("saved file", ["", "\n", "{}", '{"consentWithheld": {}}', "{", "[]", "null", "1"].map(Pairing.holdsRecords), [true, true, true, true, false, false, false, false]);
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
      checkRefusals();
      checkSavedRefusals();
      checkConsent();
      checkTargets();
      checkSavedFile();
      checkPlacement();
      checkServices();
      console.info("BLUETOOTH_PAIRING_UNITS: PASS");
    } catch (error) {
      console.error(error.stack, String(error));
    }
    Qt.callLater(Qt.quit);
  }
}
