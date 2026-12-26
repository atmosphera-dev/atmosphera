import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Widgets

// The list shows the rows its owner gives it, also after a click or a drag,
// whether the owner accepted it or refused it.
ShellRoot {
  id: root
  property bool accepts: true
  property var rows: list("abcd")
  property var asked: []

  function list(ids) {
    return ids.split("").map(id => ({
      id: id,
      text: id,
      enabled: true
    }));
  }

    Window {
    width: 900
    height: 900
    visible: true

    NReorderCheckboxes {
    id: boxes
    width: 800
    model: root.rows
    requestToggle: (index, enabled) => {
    root.asked = root.asked.concat("toggle " + index + " " + enabled);
    if (root.accepts)
    root.rows = root.rows.map((row, i) => i === index ? Object.assign({}, row, {
    enabled: enabled
  }) : row);
  }
    requestReorder: (from, to) => {
    root.asked = root.asked.concat("move " + from + " " + to);
    if (!root.accepts)
    return;
    const rows = root.rows.slice();
    rows.splice(to, 0, rows.splice(from, 1)[0]);
    root.rows = rows;
  }
    onItemToggled: root.asked = root.asked.concat("signal")
    onItemsReordered: root.asked = root.asked.concat("signal")
  }

    SharedControlSteps {
    id: steps
    anchors.fill: parent
    z: -1

    function delegates() {
    return all(boxes, item => item.itemEnabled !== undefined).sort((a, b) => a.y - b.y);
  }
    // The rows on screen from top to bottom, once each is in its place
    function shown() {
    const rows = delegates();
    const placed = rows.every((row, i) => row.index === i && Math.abs(row.y - i * (row.height + boxes.spacing)) < 0.5);
    return placed ? rows.map(row => row.text + (row.itemEnabled ? "" : "-")).join("") : "moving";
  }
    function toggle(index) {
    click(delegates()[index], boxes.baseSize * 1.5 + Style.marginS);
  }
    function move(from, to) {
    const row = delegates()[from];
    drag(row, 5, row.height / 2, (to - from) * (row.height + boxes.spacing));
  }
    function edit(name, accepts, act, asked, rows) {
    return {
    name: name,
    act: () => {
    root.asked = [];
    root.accepts = accepts;
    act();
  },
    settle: 2,
    until: () => root.asked.join() === asked && shown() === rows
  };
  }
    function refusals() {
    const toggled = edit("a refused toggle leaves the row as it was", false, () => toggle(1), "toggle 1 false", "abcd");
    const moved = edit("a refused move puts the row back", false, () => move(0, 2), "move 0 2", "abcd");
    const dropped = edit("a drop on its own slot asks for nothing", true, () => drag(delegates()[1], 5, 5, 6), "", "abcd");
    return [toggled, moved, dropped];
  }
    function edits() {
    const toggled = edit("an accepted toggle shows", true, () => toggle(1), "toggle 1 false", "ab-cd");
    const moved = edit("so does an accepted move", true, () => move(3, 0), "move 3 0", "dab-c");
    const later = edit("later rows of the owner show too", true, () => root.rows = list("cab"), "", "cab");
    const again = edit("and the next click counts from them", true, () => toggle(0), "toggle 0 false", "c-ab");
    return [toggled, moved, later, again];
  }

    Component.onCompleted: run(refusals().concat(edits()))
  }
  }
  }
