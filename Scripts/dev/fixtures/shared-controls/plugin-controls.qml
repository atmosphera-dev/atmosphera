import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Widgets

// The controls as plugins use them, without a request callback. A control then keeps
// its own value and says so in the order plugins were written for. This has to pass
// on every version, so it uses nothing that an older one doesn't have.
ShellRoot {
  id: root
  property var heard: []
  property int openTab: 0
  property int storedNumber: 5
  property string storedColor: ""
  property var storedRows: list("abcd")

  function list(ids) {
    return ids.split("").map(id => ({
      id: id,
      text: id,
      enabled: true,
      required: id === "a"
    }));
  }

    // Every row in its order, with - for one that is off
    function names(rows) {
    return rows.map(row => row.id + (row.enabled ? "" : "-")).join("");
  }

    function hear(text) {
    heard = heard.concat(text);
  }

    Window {
    id: window
    width: 1000
    height: 1000
    visible: true

    ColumnLayout {
    width: 800
    spacing: 20

    // Bar and view bound to each other, buttons without onClicked
    NTabBar {
    id: mutualBar
    Layout.fillWidth: true
    currentIndex: mutualView.currentIndex
    NTabButton {
    text: "one"
    tabIndex: 0
    checked: mutualBar.currentIndex === 0
  }
    NTabButton {
    text: "two"
    tabIndex: 1
    checked: mutualBar.currentIndex === 1
  }
    NTabButton {
    text: "three"
    tabIndex: 2
    checked: mutualBar.currentIndex === 2
  }
  }
    NTabView {
    id: mutualView
    currentIndex: mutualBar.currentIndex
    Item {
    implicitHeight: 20
  }
    Item {
    implicitHeight: 20
  }
    Item {
    implicitHeight: 20
  }
  }

    // The page stores the index when the bar's own changes
    NTabBar {
    id: storingBar
    Layout.fillWidth: true
    currentIndex: root.openTab
    onCurrentIndexChanged: {
    root.hear("index " + currentIndex);
    root.openTab = currentIndex;
  }
    Repeater {
    model: 2
    NTabButton {
    required property int index
    text: "tab " + index
    tabIndex: index
    checked: root.openTab === index
    onClicked: root.hear("clicked " + index + " at " + storingBar.currentIndex)
  }
  }
  }

    // Nothing bound to the bar but its own buttons
    NTabBar {
    id: loneBar
    property bool admits: true
    Layout.fillWidth: true
    changeAdmission: () => admits
    NTabButton {
    text: "one"
    tabIndex: 0
    checked: loneBar.currentIndex === 0
  }
    NTabButton {
    text: "two"
    tabIndex: 1
    checked: loneBar.currentIndex === 1
    onClicked: root.hear("lone")
  }
  }

    NSpinBox {
    id: number
    value: root.storedNumber
    to: 500
    onValueChanged: {
    root.hear("changed " + value);
    root.storedNumber = value;
  }
    onValueModified: value => root.hear("modified " + value + " at " + number.value)
  }
    NSpinBox {
    id: loneNumber
    value: 3
  }

    NColorChoice {
    id: choice
    currentKey: "none"
    onCurrentKeyChanged: root.hear("key " + currentKey)
    onSelected: key => {
    root.hear("selected " + key + " at " + choice.currentKey);
    root.storedColor = choice.currentKey;
  }
  }
    // The page stores the list the control has changed
    NReorderCheckboxes {
    id: rows
    Layout.fillWidth: true
    model: root.storedRows
    disabledIds: ["d"]
    onModelChanged: root.hear("list " + root.names(model))
    onItemToggled: (index, enabled) => {
    root.hear("toggled " + index + " " + enabled);
    root.storedRows = rows.model;
  }
    onItemsReordered: (from, to) => {
    root.hear("moved " + from + " " + to);
    root.storedRows = rows.model;
  }
  }
    NReorderCheckboxes {
    id: loneRows
    Layout.fillWidth: true
    Component.onCompleted: model = root.list("abcd")
  }
    // Read later, without a handler
    NColorPicker {
    id: picker
    Layout.preferredWidth: 300
    selectedColor: "#112233"
    onSelectedColorChanged: root.hear("color " + selectedColor)
    onColorSelected: color => root.hear("selected " + color + " at " + picker.selectedColor)
  }
  }

    SharedControlSteps {
    id: steps
    anchors.fill: parent
    z: -1

    function buttons(bar) {
    return all(bar, item => item.selectTab !== undefined);
  }
    function lit(bar) {
    return buttons(bar).filter(button => button.checked).map(button => button.tabIndex).join();
  }
    function seen(view) {
    return Array.from(view.contentItems).map((page, index) => page.visible ? index : -1).filter(index => index >= 0).join();
  }
    function field(control) {
    return one(control, item => item.validator !== undefined && typeof item.applyValue === "function");
  }
    function plus(control) {
    return all(control, item => item.containsMouse !== undefined && item.cursorShape === Qt.PointingHandCursor)[1];
  }
    function type(control, value) {
    const input = field(control);
    input.forceActiveFocus();
    input.selectAll();
    for (const digit of String(value))
    key(Qt.Key_0 + Number(digit));
    key(Qt.Key_Return);
  }
    function circle(key) {
    return one(choice, item => item.isSelected !== undefined && item.modelData.key === key);
  }
    function step(name, act, heard, until) {
    return {
    name: name,
    act: () => {
    root.heard = [];
    act();
  },
    settle: 2,
    until: () => JSON.stringify(root.heard) === JSON.stringify(heard) && until()
  };
  }
    function row(control, index) {
    return all(control, item => item.itemEnabled !== undefined).find(item => item.index === index);
  }
    function toggle(control, index) {
    click(row(control, index), control.baseSize * 1.5 + Style.marginS);
  }
    function move(control, from, to) {
    const item = row(control, from);
    drag(item, 5, item.height / 2, (to - from) * (item.height + control.spacing));
  }
    // What is on screen, from top to bottom
    function seenRows(control) {
    const rows = all(control, item => item.itemEnabled !== undefined).sort((a, b) => a.y - b.y);
    return root.names(rows.map(item => ({
    id: item.text,
    enabled: item.itemEnabled
  })));
  }
    function listSteps() {
    const toggled = step("a list has the new state when the page hears of it", () => toggle(rows, 1), ["list ab-cd", "toggled 1 false"], () => root.names(root.storedRows) === "ab-cd" && seenRows(rows) === "ab-cd");
    const moved = step("and the new order", () => move(rows, 0, 2), ["list b-cad", "moved 0 2"], () => root.names(root.storedRows) === "b-cad" && seenRows(rows) === "b-cad");
    const fixed = step("required and disabled rows stay", () => {
    toggle(rows, 2);
    toggle(rows, 3);
    move(rows, 3, 0);
  }, [], () => seenRows(rows) === "b-cad");
    const lone = step("a list nobody listens to keeps its changes", () => {
    toggle(loneRows, 2);
    move(loneRows, 3, 1);
  }, [], () => seenRows(loneRows) === "adbc-" && root.names(loneRows.model) === "adbc-");
    return [toggled, moved, fixed, lone];
  }
    function pickerOpen() {
    return all(window.contentItem, item => typeof item.updateColor === "function").length === 1;
  }
    function pickColor(color) {
    const hex = one(window.contentItem, item => item.inputItem !== undefined && /^#/.test(item.text));
    hex.text = color;
    hex.editingFinished();
    click(one(window.contentItem, item => item.text === I18n.tr("common.apply") && item.outlined !== undefined));
  }

    Component.onCompleted: run([step("a bar and view bound to each other open the clicked tab", () => click(buttons(mutualBar)[2]), [], () => lit(mutualBar) === "2" && seen(mutualView) === "2"), step("and the next one", () => click(buttons(mutualBar)[1]), [], () => lit(mutualBar) === "1" && seen(mutualView) === "1"), step("and the first again", () => click(
    buttons(mutualBar)[0]), [], () => lit(mutualBar) === "0" && seen(mutualView) === "0"), step("a page hears the click before the bar's new index", () => click(buttons(storingBar)[1]), ["clicked 1 at 0", "index 1"], () => root.openTab === 1 && lit(storingBar) === "1"), step("and stores the way back too", () => click(buttons(storingBar)[0]),
    ["clicked 0 at 1", "index 0"], () => root.openTab === 0 && lit(storingBar) === "0"), step("a bar that may not change neither clicks nor moves", () => {
    loneBar.admits = false;
    click(buttons(loneBar)[1]);
  }, [], () => lit(loneBar) === "0"), step("a bar nobody listens to moves itself", () => {
    loneBar.admits = true;
    click(buttons(loneBar)[1]);
  }, ["lone"], () => lit(loneBar) === "1"), same("a request says that it was taken", () => [loneBar.requestIndex(0), loneBar.currentIndex], [true, 0]), step("a page stores the number when it changes", () => click(plus(number)), ["changed 6", "modified 6 at 6"], () => root.storedNumber === 6 && field(number).text === "6"), step("also a typed one", () => type(
    number, 42), ["changed 42", "modified 42 at 42"], () => root.storedNumber === 42 && field(number).text === "42"), step("the same number again is no change", () => type(number, 42), ["modified 42 at 42"], () => root.storedNumber === 42), step("a number nobody listens to counts by itself", () => {
    click(plus(loneNumber));
    click(plus(loneNumber));
  }, [], () => loneNumber.value === 5 && field(loneNumber).text === "5"), step("a chosen key is there when the page hears of it", () => click(circle("primary")), ["key primary", "selected primary at primary"], () => root.storedColor === "primary" && circle("primary").isSelected), step("the picker opens", () => click(picker), [], pickerOpen), step(
    "a picked color is there when the page hears of it, and stays", () => pickColor("#445566"), ["color #445566", "selected #445566 at #445566"], () => picker.selectedColor.toString() === "#445566")].concat(listSteps()))
  }
  }
  }
