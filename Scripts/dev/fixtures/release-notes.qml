// Long release notes in their real hosts. release-notes-regression.py runs one
// case per process; a layout that never ends keeps the process from answering.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Changelog
import qs.Modules.Panels.Settings
import qs.Services
import qs.Widgets

ShellRoot {
  id: root
  readonly property string scenario: Quickshell.env("NOTES_CASE")
  property string since: Quickshell.env("NOTES_SINCE")
  property var steps: []
  property int turns: 0
  property bool answered: false
  property bool started: false
  // What was answered, in order, with the number of pieces laid out by then.
  property var order: []
  property int widthChanges: 0
  property int laidOutBefore: -1

  SettingsBootstrap {
    id: directories
  }
  IpcHandler {
    target: "notes"
    function answer(): string {
      if (root.steps[0]?.name !== "ipc")
        return "not yet";
      root.answered = true;
      return "answered";
    }
    // Everything at once: a view as high as the whole history. The runner calls
    // "progress" next, which tells how far the layout is when it is answered.
    function start(): string {
      if (root.steps[0]?.name !== "wait for start")
        return "not yet";
      host.active = true;
      root.started = true;
      return "started";
    }
    function progress(): string {
      const count = root.notes().laidOutCount;
      root.order = root.order.concat("ipc at " + count);
      return count + " of " + root.notes().pieceCount;
    }
  }

  function fail(message) {
    console.log("NOTES_FAIL|" + message);
    Qt.exit(1);
  }
  function check(ok, message) {
    if (!ok)
      throw new Error(message);
  }
  function find(item, test) {
    for (const child of item?.children ?? []) {
      const found = test(child) ? child : find(child, test);
      if (found)
        return found;
    }
    return null;
  }
  readonly property var isNotes: item => "laidOutCount" in item && "viewport" in item
  function notes() {
    const found = find(host.item, isNotes);
    check(found, "the notes are not laid out in pieces");
    return found;
  }
  function pieces() {
    return Array.from(notes().children).filter(item => "laidOut" in item);
  }
  function flickable() {
    return notes().viewport.contentItem;
  }
  function top(item) {
    return item.mapToItem(flickable(), 0, 0).y;
  }
  function shown(item) {
    return top(item) < flickable().height && top(item) + item.height > 0;
  }
  function words(text) {
    return text.replace(/\ufffc/g, "").split(/\s+/).filter(word => word !== "").join(" ");
  }
  // True once nothing has been laid out for some turns of the event loop.
  function settled() {
    const count = notes().laidOutCount;
    if (count !== laidOutBefore) {
      laidOutBefore = count;
      turns = 0;
    }
    return turns > 10;
  }

  FloatingWindow {
    visible: true
    implicitWidth: 1000
    implicitHeight: 700
    color: "white"
    Loader {
      id: host
      anchors.fill: parent
      active: false
      sourceComponent: root.scenario === "settings" ? settings : root.scenario === "dialog" ? dialog : root.scenario === "everything" ? everything : root.scenario === "following" ? following : root.scenario === "kept" ? kept : root.scenario === "bounds" ? bounds : fitting
    }
  }
  Component {
    id: settings
    SettingsContent {
      screen: Quickshell.screens[0]
    }
  }
  Component {
    id: dialog
    ChangelogContent {
      version: Version.currentVersion
      previousVersion: Quickshell.env("NOTES_SINCE")
      notes: Version.notesForRange(root.since, Version.currentReleaseVersion)
      notesUrl: Version.changelogUrl
    }
  }
  Component {
    id: everything
    Item {
      ChangelogContent {
        width: 800
        height: 200000
        version: Version.currentVersion
        notes: Version.changelogHistory
        notesUrl: Version.changelogUrl
      }
    }
  }
  // The whole text at once, for comparison.
  Component {
    id: whole
    NImageText {
      wrapMode: Text.WordWrap
      format: "markdown"
      visible: false
    }
  }
  // A scroll view that is as high as its text, inside another one.
  Component {
    id: following
    NScrollView {
      id: outer
      horizontalPolicy: ScrollBar.AlwaysOff
      reserveScrollbarSpace: false
      Loader {
        width: outer.availableWidth
        sourceComponent: NTabView {
          Item {}
          ColumnLayout {
            spacing: 0
            ColumnLayout {
              Layout.fillWidth: true
              Layout.fillHeight: true
              Layout.margins: Style.marginL
              NScrollView {
                id: inner
                objectName: "watched"
                Layout.fillWidth: true
                Layout.fillHeight: true
                horizontalPolicy: ScrollBar.AlwaysOff
                ColumnLayout {
                  width: inner.availableWidth
                  NImageText {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    format: "markdown"
                    text: Version.changelogSections[0].content.slice(0, 5000)
                  }
                }
              }
            }
          }
        }
      }
    }
  }
  // A text that fits exactly as long as no scroll bar takes room.
  Component {
    id: fitting
    Item {
      NScrollView {
        id: fits
        objectName: "watched"
        property bool more: false
        width: 700
        height: 400
        horizontalPolicy: ScrollBar.AlwaysOff
        ColumnLayout {
          width: fits.availableWidth
          NImageText {
            objectName: "text"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            format: "markdown"
            text: Version.changelogSections[0].content.slice(0, 3000) + (fits.more ? "\n\nMore.".repeat(10) : "")
          }
        }
      }
    }
  }
  // Content that is higher when it is wider, like an image: without the room it
  // overflows, with it it fits. The room stays, until one of the sizes changes.
  Component {
    id: kept
    Item {
      NScrollView {
        id: keeps
        objectName: "watched"
        property real extra: 0
        width: 700
        height: 400
        horizontalPolicy: ScrollBar.AlwaysOff
        ColumnLayout {
          width: keeps.availableWidth
          Item {
            Layout.fillWidth: true
            implicitHeight: (width > 695 ? 410 : 390) + keeps.extra
          }
        }
      }
    }
  }
  // Content that becomes shorter while the wheel scrolls to its end.
  Component {
    id: bounds
    Item {
      NScrollView {
        id: shrinks
        objectName: "watched"
        property real long: 5000
        width: 700
        height: 400
        horizontalPolicy: ScrollBar.AlwaysOff
        Item {
          width: shrinks.availableWidth
          implicitHeight: shrinks.long
        }
      }
    }
  }
  function watched() {
    return find(host.item, item => item.objectName === "watched");
  }

  function scrollThrough(name) {
    return {
      name: name,
      run: () => {
        if (!settled())
          return false;
        const view = flickable();
        for (const piece of pieces())
          check(piece.laidOut || !shown(piece), "a visible piece is not laid out");
        if (view.contentY >= view.contentHeight - view.height - 1)
          return true;
        view.contentY = Math.min(view.contentHeight - view.height, view.contentY + view.height);
        laidOutBefore = -1;
        return false;
      }
    };
  }
  function compareWithWhole() {
    const item = notes();
    const text = whole.createObject(root.contentHost(), {
                                      width: item.width,
                                      text: item.text
                                    });
    check(item.laidOutCount === item.pieceCount, "pieces missing at the end: " + item.laidOutCount + " of " + item.pieceCount);
    check(Math.abs(item.height - text.implicitHeight) <= 1, "height " + item.height + " instead of " + text.implicitHeight);
    const texts = pieces().map(piece => find(piece, child => child instanceof NImageText).plainText());
    check(words(texts.join("\n")) === words(text.plainText()), "the words differ from the whole text");
    return true;
  }
  function contentHost() {
    return host.item;
  }
  function onlyNearPiecesLaidOut() {
    if (!settled())
      return false;
    const item = notes();
    check(item.laidOutCount > 0 && item.laidOutCount < item.pieceCount, "laid out at first: " + item.laidOutCount + " of " + item.pieceCount);
    for (const piece of pieces())
      check(!piece.laidOut || top(piece) < 3 * flickable().height, "laid out far from the visible part");
    return true;
  }

  property var anchorPiece: null
  property real anchorTop: 0
  function jumpToTheEnd() {
    const view = flickable();
    view.contentY = view.contentHeight - view.height;
    laidOutBefore = -1;
    return true;
  }
  // How far a view was scrolled past its content, at most.
  property real past: 0
  function watchBounds(view) {
    past = 0;
    view.contentItem.contentYChanged.connect(() => past = Math.max(past, -view.contentItem.contentY, view.contentItem.contentY - Math.max(0, view.contentItem.contentHeight - view.contentItem.height)));
  }
  property real restingAt: NaN
  function resting(view) {
    if (view.contentItem.contentY !== restingAt) {
      restingAt = view.contentItem.contentY;
      turns = 0;
    }
    return turns > 20;
  }
  // One long turn of the wheel to the very top. The pieces that come near on
  // the way get their real height.
  property bool wheeling: false
  property int laidOutAtTheEnd: 0
  function wheelToTheTop() {
    const view = notes().viewport;
    if (!wheeling) {
      if (!settled())
        return false;
      wheeling = true;
      watchBounds(view);
      laidOutAtTheEnd = notes().laidOutCount;
      view.applyWheelScroll(view.contentItem.contentHeight);
      return false;
    }
    if (!resting(view) || !settled())
      return false;
    check(notes().laidOutCount > laidOutAtTheEnd, "nothing got its real height on the way");
    check(view.contentItem.contentY === 0, "the wheel to the top ended at " + view.contentItem.contentY);
    check(past <= 0, "scrolled " + past + " past the content");
    return true;
  }
  // Scrolls up into pieces that only had an estimated height.
  function scrollUpSteadily() {
    if (!settled())
      return false;
    const view = flickable();
    if (anchorPiece)
      check(Math.abs(top(anchorPiece) - anchorTop) <= 1, "the visible text moved by " + (top(anchorPiece) - anchorTop));
    if (notes().laidOutCount === notes().pieceCount || view.contentY <= 0)
      return true;
    view.contentY = Math.max(0, view.contentY - view.height / 2);
    anchorPiece = pieces().find(piece => piece.laidOut && shown(piece)) ?? null;
    check(anchorPiece, "nothing laid out where the view scrolled to");
    anchorTop = top(anchorPiece);
    laidOutBefore = -1;
    return false;
  }

  // Runs in every turn until it returns true.
  function plan() {
    const history = [
            {
              name: "open",
              run: () => {
                host.active = true;
                host.item.initialize(SettingsPanel.Tab.General);
                return true;
              }
            },
            {
              name: "about",
              run: () => {
                host.item.openTab(SettingsPanel.Tab.About, 0);
                return true;
              }
            },
            {
              name: "ipc",
              run: () => answered
            },
            {
              name: "hidden",
              run: () => {
                if (!settled())
                  return false;
                check(notes().text.length > 100000, "not the whole history");
                check(notes().laidOutCount === 0, "hidden notes are laid out");
                return true;
              }
            },
            {
              name: "show",
              run: () => {
                host.item.showSubTab(1);
                answered = false;
                return true;
              }
            },
            {
              name: "ipc",
              run: () => answered
            },
            {
              name: "near",
              run: onlyNearPiecesLaidOut
            },
            scrollThrough("scroll"),
            {
              name: "compare",
              run: compareWithWhole
            }
          ];
    const updated = [
            {
              name: "open",
              run: () => {
                host.active = true;
                return true;
              }
            },
            {
              name: "ipc",
              run: () => answered
            },
            {
              name: "near",
              run: onlyNearPiecesLaidOut
            },
            {
              name: "other",
              run: () => {
                root.since = "0.1.0";
                root.since = Quickshell.env("NOTES_SINCE");
                laidOutBefore = -1;
                return true;
              }
            },
            {
              name: "near",
              run: onlyNearPiecesLaidOut
            },
            {
              name: "jump",
              run: jumpToTheEnd
            },
            {
              name: "up",
              run: scrollUpSteadily
            },
            {
              name: "other",
              run: () => {
                root.since = "0.1.0";
                root.since = Quickshell.env("NOTES_SINCE");
                laidOutBefore = -1;
                return true;
              }
            },
            {
              name: "near",
              run: onlyNearPiecesLaidOut
            },
            {
              name: "jump",
              run: jumpToTheEnd
            },
            {
              name: "wheel",
              run: wheelToTheTop
            },
            scrollThrough("scroll"),
            {
              name: "compare",
              run: compareWithWhole
            }
          ];
    const watch = {
      name: "watch",
      run: () => {
        host.active = true;
        watched().availableWidthChanged.connect(() => ++widthChanges);
        turns = 0;
        return true;
      }
    };
    const ends = {
      name: "settle",
      run: () => {
        if (turns < 30)
          return false;
        check(widthChanges <= 6, "the width changed " + widthChanges + " times");
        return true;
      }
    };
    const roomFor = expected => ({
      name: "room",
      run: () => {
        if (turns < 30)
          return false;
        const view = watched();
        check((view.rightPadding > 0) === expected, "room for the scroll bar: " + view.rightPadding);
        check(view.verticalScrollable === expected, "overflow: " + view.verticalScrollable);
        check(widthChanges <= 6, "the width changed " + widthChanges + " times");
        widthChanges = 0;
        return true;
      }
    });
    const roomKept = {
      name: "kept",
      run: () => {
        if (turns < 30)
          return false;
        const view = watched();
        check(view.rightPadding > 0 && !view.verticalScrollable, "the room was given back: " + view.rightPadding + ", overflow " + view.verticalScrollable);
        check(widthChanges <= 6, "the width changed " + widthChanges + " times");
        widthChanges = 0;
        return true;
      }
    };
    const change = act => ({
      name: "change",
      run: () => {
        act(watched());
        turns = 0;
        return true;
      }
    });
    // As high as the text is without room for a scroll bar, or with it.
    const asHighAsAt = width => change(view => {
      const text = whole.createObject(host.item, {
                                        width: width,
                                        text: find(view, item => item.objectName === "text").text
                                      });
      view.height = Math.ceil(text.implicitHeight);
      text.destroy();
    });
    const more = change(view => view.more = true);
    const less = change(view => view.more = false);
    return {
      settings: history,
      everything: [
        {
          name: "wait for start",
          run: () => started
        },
        {
          name: "layout",
          run: () => {
            const count = notes().laidOutCount;
            if (count < notes().pieceCount) {
              order = order.concat("timer at " + count);
              return false;
            }
            check(notes().text.length > 100000, "not the whole history");
            return true;
          }
        },
        {
          name: "order",
          run: () => {
            const before = kind => order.filter(entry => entry.startsWith(kind) && parseInt(entry.split(" at ")[1]) < notes().pieceCount);
            console.log("NOTES_ORDER|" + JSON.stringify(order));
            check(before("ipc").length > 0, "no IPC call was answered before all notes were laid out");
            check(before("timer").length > 0, "no timer ran before all notes were laid out");
            return true;
          }
        },
        {
          name: "compare",
          run: compareWithWhole
        }
      ],
      dialog: updated,
      following: [watch, ends],
      bounds: [watch, change(view => {
        watchBounds(view);
        view.applyWheelScroll(-10000);
        view.long = 1500;
      }),
        {
          name: "end",
          run: () => {
            const view = watched();
            if (!resting(view))
              return false;
            check(view.contentItem.contentHeight === 1500 && view.contentItem.contentY === 1100, "the wheel to the end ended at " + view.contentItem.contentY);
            check(past <= 0, "scrolled " + past + " past the content");
            return true;
          }
        },
        change(view => {
          // Two pieces above grow in one turn, before the content is laid out.
          view.shiftContent(100, 50);
          view.shiftContent(250, 50);
          view.long = 1600;
        }),
        {
          name: "both",
          run: () => {
            const view = watched();
            if (!resting(view))
              return false;
            check(view.contentItem.contentHeight === 1600 && view.contentItem.contentY === 1200, "the visible part moved to " + view.contentItem.contentY);
            return true;
          }
        }
      ],
      kept: [watch, roomKept, change(view => view.height = 420), roomFor(false), change(view => view.height = 400), roomKept, change(view => view.extra = -50), roomFor(false), change(view => view.extra = 0), roomKept, change(view => view.extra = -5), roomKept, change(view => view.width = 690), roomFor(false)],
      // Room is taken and given back every time, not only once.
      fitting: [watch, roomFor(true), asHighAsAt(690), roomFor(false), more, roomFor(true), less, roomFor(false), more, roomFor(true), less, roomFor(false), more, asHighAsAt(700), ends, less, ends]
    }[scenario];
  }

  Component.onCompleted: Version.init()
  Timer {
    interval: 20
    repeat: true
    running: directories.ready && Settings.isLoaded && I18n.isLoaded && Version.versionKnown && Version.changelogSections.length > 0
    property bool planned: false
    onTriggered: {
      ++root.turns;
      try {
        if (!planned) {
          planned = true;
          root.steps = root.plan();
        }
        if (root.steps[0].run()) {
          console.log("NOTES_STEP|" + root.steps[0].name);
          root.steps = root.steps.slice(1);
          root.laidOutBefore = -1;
        }
        if (!root.steps.length) {
          stop();
          console.log("NOTES_PASS|" + root.scenario);
          Qt.exit(0);
        }
      } catch (error) {
        stop();
        root.fail(root.steps[0]?.name + ": " + error.message);
      }
    }
  }
}
