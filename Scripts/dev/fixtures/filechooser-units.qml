import Fio
import QtQuick
import QtQuick.Layouts
import QtTest
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "../../../Helpers/PortalPaths.js" as PortalPaths
import "../../../Modules/FileChooser/FileScroll.js" as FileScroll
import "../../../Services/Files/FileOperationState.js" as OperationState
import "../../../Services/Files/FilePaths.js" as LocalPaths
import "filechooser-bar-layout.js" as BarLayoutCases
import "filechooser-empty-menu.js" as EmptyMenuCases
import "filechooser-extensions.js" as ExtensionCases
import "filechooser-icon-cases.js" as IconCases
import "filechooser-listing.js" as ListingCases
import "filechooser-locations.js" as LocationCases
import "filechooser-navigation.js" as NavigationCases
import "filechooser-operation-files.js" as OperationFileCases
import "filechooser-operations.js" as OperationCases
import "filechooser-overlay.js" as OverlayCases
import "filechooser-path-layout.js" as PathLayoutCases
import "filechooser-paths.js" as PathCases
import "filechooser-places.js" as PlaceCases
import "filechooser-preview-layout.js" as PreviewLayoutCases
import "filechooser-preview-samples.js" as PreviewSamples
import "filechooser-questions.js" as QuestionCases
import "filechooser-views.js" as ViewCases
import qs.Commons
import qs.Modules.FileChooser
import qs.Services.Files
import qs.Services.Plugins
import qs.Services.Power
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  readonly property string base: Quickshell.env("FILECHOOSER_UNIT_ROOT")
  readonly property string aux: Quickshell.env("FILECHOOSER_UNIT_AUX")
  readonly property var locationCases: JSON.parse(Quickshell.env("FILECHOOSER_LOCATION_CASES"))
  property var steps: []
  property int phase: 0
  property int ticks: 0
  property var request: null
  property var responses: []
  property string beforeMemory: ""
  property var beforeNames: []
  property double staleStarted: 0
  property var tooltipOwner: null
  property var expectedRecentFolders: []
  property int selectionChanges: 0
  property bool appearingArmed: false
  property bool appearedAfterCheck: false
  property var favoriteActions: []
  property var tooltipGateEvents: []
  QtObject {
    id: gateApi
    function showTooltip(item, content, options) {
      root.tooltipGateEvents.push(["show", content]);
    }
    function updateTooltip(item, content) {
      root.tooltipGateEvents.push(["update", content]);
    }
    function hideTooltip(item) {
      root.tooltipGateEvents.push(["hide"]);
    }
  }
  HoverTooltipGate {
    id: tooltipGateSample
    tooltipApi: gateApi
  }
  HoverTooltipGate {
    id: legacyTooltipGate
  }
  Item {
    id: reusedTooltipItem
    property string presentationIdentity: "/before.txt"
  }
  function buildTooltipGateTests() {
    step(() => true, function () {
      tooltipGateEvents = [];
      tooltipGateSample.contentMoved();
      tooltipGateSample.showTooltip(favoriteOutside, "held", {});
      same("tooltip-gate.held", tooltipGateEvents, []);
      tooltipGateSample.updateTooltip(favoriteOutside, "updated");
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.released", tooltipGateEvents, [["show", "updated"]]);
      tooltipGateSample.contentMoved();
      same("tooltip-gate.closed", tooltipGateEvents, [["show", "updated"], ["hide"]]);
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.same-tile-restored", tooltipGateEvents, [["show", "updated"], ["hide"], ["show", "updated"]]);
      tooltipGateSample.updateTooltip(favoriteOutside, "live");
      same("tooltip-gate.live-update", tooltipGateEvents[3], ["update", "live"]);
      tooltipGateSample.contentMoved();
      tooltipGateSample.hideTooltip(favoriteOutside);
      var count = tooltipGateEvents.length;
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.withdrawn", tooltipGateEvents.length, count);
      tooltipGateSample.contentMoved();
      tooltipGateSample.showTooltip(favoriteOutside, "preview unavailable", {});
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.artwork-request", tooltipGateEvents[tooltipGateEvents.length - 1], ["show", "preview unavailable"]);
      tooltipGateSample.hideTooltip(favoriteOutside);
      legacyTooltipGate.showTooltip(favoriteOutside, "legacy", {
                                      delayMs: 700
                                    });
      report("tooltip-gate.legacy", TooltipService.pendingTooltip?.targetItem === favoriteOutside);
      legacyTooltipGate.contentMoved();
      report("tooltip-gate.legacy-closed", TooltipService.pendingTooltip === null);
      legacyTooltipGate.pointerMoved();
      report("tooltip-gate.legacy-restored", TooltipService.pendingTooltip?.targetItem === favoriteOutside);
      legacyTooltipGate.hideTooltip(favoriteOutside);
    });
    step(() => true, function () {
      tooltipGateEvents = [];
      reusedTooltipItem.presentationIdentity = "/before.txt";
      tooltipGateSample.contentMoved();
      tooltipGateSample.showTooltip(reusedTooltipItem, "before", {});
      reusedTooltipItem.presentationIdentity = "/after.txt";
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.reused-held-dropped", tooltipGateEvents, []);
      same("tooltip-gate.reused-held-cleared", tooltipGateSample._held, null);
      tooltipGateSample.hideTooltip(reusedTooltipItem);

      tooltipGateEvents = [];
      reusedTooltipItem.presentationIdentity = "/before.txt";
      tooltipGateSample.showTooltip(reusedTooltipItem, "before", {});
      tooltipGateSample.contentMoved();
      reusedTooltipItem.presentationIdentity = "/after.txt";
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.reused-current-dropped", tooltipGateEvents, [["show", "before"], ["hide"]]);
      tooltipGateSample.hideTooltip(reusedTooltipItem);

      tooltipGateEvents = [];
      tooltipGateSample.contentMoved();
      tooltipGateSample.showTooltip(reusedTooltipItem, "after", {});
      reusedTooltipItem.presentationIdentity = "/updated.txt";
      tooltipGateSample.updateTooltip(reusedTooltipItem, "updated");
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.held-identity-refreshed", tooltipGateEvents, [["show", "updated"]]);
      reusedTooltipItem.presentationIdentity = "/live.txt";
      tooltipGateSample.updateTooltip(reusedTooltipItem, "live");
      tooltipGateSample.contentMoved();
      tooltipGateSample.pointerMoved();
      same("tooltip-gate.current-identity-refreshed", tooltipGateEvents.slice(-1), [["show", "live"]]);
      tooltipGateSample.hideTooltip(reusedTooltipItem);
    });
  }
  property var descriptorSample: null
  Component {
    id: descriptorComponent
    FileEntry {
      name: "before.txt"
      path: "/before.txt"
      directory: false
      bytes: 0
      modified: 0
      property int descriptorChanges: 0
      onIconDescriptorChanged: descriptorChanges++
    }
  }
  function buildScrollWorkTests() {
    step(() => true, function () {
      same("scroll.range-grid-start", FileScroll.shownRange(0, 200, 100, 4, 100), {
             first: 0,
             last: 11
           });
      same("scroll.range-grid-middle", FileScroll.shownRange(250, 200, 100, 4, 100), {
             first: 4,
             last: 23
           });
      same("scroll.range-grid-end", FileScroll.shownRange(2300, 200, 100, 4, 100), {
             first: 88,
             last: 99
           });
      same("scroll.range-short", FileScroll.shownRange(0, 200, 100, 4, 2), {
             first: 0,
             last: 1
           });
      same("scroll.range-compact", FileScroll.shownRange(500 - 100, 600, 200, 3, 100), {
             first: 3,
             last: 17
           });
      same("scroll.range-list", FileScroll.shownRange(100, 200, 50, 1, 100), {
             first: 1,
             last: 6
           });
      same("scroll.range-empty", FileScroll.shownRange(0, 200, 100, 4, 0), {
             first: 0,
             last: -1
           });
      descriptorSample = descriptorComponent.createObject(favoriteWindow.contentItem);
      descriptorSample.descriptorChanges = 0;
      descriptorSample.name = "after.png";
    });
    step(() => descriptorSample.iconDescriptor.type === "image", function () {
      descriptorSample.path = "/after.png";
    });
    step(() => true, function () {
      same("icons.one-descriptor-per-file", descriptorSample.descriptorChanges, 1);
      descriptorSample.directory = true;
    });
    step(() => descriptorSample.iconDescriptor.type === "folder", function () {
      descriptorSample.descriptorChanges = 0;
      descriptorSample.path = "/different-folder";
    });
    step(() => true, function () {
      same("icons.folder-reads-path", descriptorSample.descriptorChanges, 1);
      descriptorSample.destroy();
      descriptorSample = null;
    });
  }
  FloatingWindow {
    id: favoriteWindow
    visible: favoriteSample.active || placeStyleSample.active || sidebarRailSample.active
    implicitWidth: 220
    implicitHeight: 300
    minimumSize: Qt.size(implicitWidth, implicitHeight)
    maximumSize: minimumSize
    TextInput {
      id: favoriteOutside
      x: 8
      y: 250
      width: 190
      height: 30
      activeFocusOnTab: true
    }
    Item {
      TestEvent {
        id: favoriteInput
      }
    }
  }
  Loader {
    id: popupSample
    active: false
    sourceComponent: FloatingWindow {
      implicitWidth: 640
      implicitHeight: 480
      minimumSize: Qt.size(implicitWidth, implicitHeight)
      maximumSize: minimumSize
      visible: true
      property alias boundsItem: sampleBounds
      property alias anchorItem: sampleAnchor
      property alias rowItem: sampleRow
      property alias popup: samplePopup
      property alias menu: sampleMenu
      property alias input: popupInput
      Item {
        id: sampleBounds
        x: 80
        y: 60
        width: 300
        height: 200
        Item {
          id: sampleRow
          x: 0
          y: 0
          width: parent.width
          height: 60
        }
        Item {
          id: sampleAnchor
          x: 250
          y: 170
          width: 40
          height: 30
          ChooserPopup {
            id: samplePopup
            popupBounds: sampleBounds
            implicitWidth: 280
            implicitHeight: 140
            padding: 0
            contentItem: Item {}
          }
          ChooserMenu {
            id: sampleMenu
            popupBounds: sampleBounds
            title: "Many folders"
            entries: Array.from({
                                  length: 60
                                }, (_, i) => ({
                                  key: String(i),
                                  name: "Folder " + i
                                }))
          }
        }
      }
      Item {
        TestEvent {
          id: popupInput
        }
      }
    }
  }
  function buildPopupTests() {
    var sample;
    function frame() {
      var popup = sample.popup;
      return popup.contentItem.mapToItem(sample.boundsItem, -popup.leftPadding, -popup.topPadding, popup.width, popup.height);
    }
    function fits() {
      var r = frame(), bounds = sample.boundsItem;
      return r.x >= -.5 && r.y >= -.5 && r.x + r.width <= bounds.width + .5 && r.y + r.height <= bounds.height + .5;
    }
    function clearsAnchor() {
      var r = frame(), anchor = sample.anchorItem;
      return r.y + r.height <= anchor.y + .5 || r.y >= anchor.y + anchor.height - .5;
    }
    step(() => Settings.isLoaded && I18n.isLoaded, function () {
      popupSample.active = true;
    });
    step(() => popupSample.item?.contentItem.Window.active === true, function () {
      sample = popupSample.item;
      sample.popup.open();
    });
    step(() => sample.popup.opened, function () {
      report("popup.mapped-parent-origin", fits() && clearsAnchor(), frame());
      sample.anchorItem.x = 10;
      sample.anchorItem.y = 10;
    });
    step(() => Math.abs(frame().x - 10) < .5, function () {
      report("popup.open-anchor-move", fits() && clearsAnchor(), frame());
      sample.popup.anchorItem = sample.rowItem;
    });
    step(() => true, function () {
      report("popup.full-row-is-vertical-anchor", frame().y >= sample.rowItem.height - .5, frame());
      sample.popup.anchorItem = sample.anchorItem;
      sample.boundsItem.width = 180;
      sample.boundsItem.height = 100;
      sample.boundsItem.x = 160;
    });
    step(() => sample.popup.width === 180 && sample.popup.height === 60, function () {
      report("popup.open-bounds-resize", fits() && clearsAnchor(), frame());
      sample.popup.close();
      sample.boundsItem.height = 240;
      sample.boundsItem.width = 300;
      sample.menu.open();
    });
    step(() => sample.menu.opened, function () {
      sample.input.keyClick(Qt.Key_End, Qt.NoModifier, 0);
    });
    step(() => sample.menu.geometry().rowHeight > 0 && sample.menu.geometry().top >= -.5 && sample.menu.geometry().bottom <= sample.menu.geometry().contentHeight + .5, function () {
      var g = sample.menu.geometry();
      report("popup.menu-key-scroll-contained", g.rowHeight > 0 && g.top >= -.5 && g.contentY > 0, g);
      sample.input.mouseWheel(sample.menu.contentItem, 20, sample.menu.contentItem.height - 5, Qt.NoButton, Qt.NoModifier, 0, 120, 0);
    });
    step(() => true, function () {
      var g = sample.menu.geometry();
      report("popup.menu-pointer-scroll", g.contentY > 0 && g.bottom > g.contentHeight, g);
      popupSample.active = false;
      gc();
    });
  }
  Loader {
    id: questionSample
    active: false
    sourceComponent: FloatingWindow {
      id: sampleQuestionWindow
      visible: true
      implicitWidth: 800
      implicitHeight: 600
      minimumSize: Qt.size(implicitWidth, implicitHeight)
      maximumSize: minimumSize
      property bool questionOpen: false
      property var answers: []
      property alias question: sampleQuestion
      property alias field: questionName.inputItem
      property alias opener: questionOpener
      property alias input: questionInput
      ColumnLayout {
        anchors.fill: parent
        enabled: !sampleQuestionWindow.questionOpen
        ChooserTextField {
          id: questionName
          Layout.fillWidth: true
          accessibleName: "Question origin"
          text: "Keep this name"
        }
        ChooserButton {
          id: questionOpener
          text: "Ask again"
          onClicked: sampleQuestionWindow.questionOpen = true
        }
        Item {
          Layout.fillHeight: true
        }
      }
      FileQuestion {
        id: sampleQuestion
        anchors.fill: parent
        visible: sampleQuestionWindow.questionOpen
        title: "Replace Alpha.txt?"
        description: "A file with this name already exists in fixtures."
        items: [
          {
            path: root.base + "/Alpha.txt",
            name: "Alpha.txt",
            size: 20,
            modified: 1100000000000
          }
        ]
        safeLabel: "Change name"
        confirmLabel: "Replace"
        onSafeAnswer: {
          sampleQuestionWindow.answers = sampleQuestionWindow.answers.concat("safe");
          sampleQuestionWindow.questionOpen = false;
        }
        onConfirmed: all => {
          sampleQuestionWindow.answers = sampleQuestionWindow.answers.concat(all ? "all" : "one");
          sampleQuestionWindow.questionOpen = false;
        }
      }
      Item {
        TestEvent {
          id: questionInput
        }
      }
    }
  }
  function buildQuestionTests() {
    var sample;
    step(() => Settings.isLoaded && I18n.isLoaded, function () {
      questionSample.active = true;
    });
    step(() => questionSample.item !== null && questionSample.item.contentItem.Window.active, function () {
      sample = questionSample.item;
      sample.field.forceActiveFocus();
      sample.field.select(0, 4);
    });
    step(() => sample.field.activeFocus, function () {
      sample.questionOpen = true;
    });
    step(() => sample.question.activeFocus, function () {
      same("questions.safe-default", sample.contentItem.Window.activeFocusItem.Accessible.name, "Change name");
      report("questions.a11y-keeps-path", sample.question.Accessible.description.includes(root.base + "/Alpha.txt"), sample.question.Accessible.description);
      var state = sample.question.snapshot(sample.contentItem);
      report("questions.card-over-light-veil", state.veilOpacity > 0 && state.veilOpacity < .7 && state.frame.x > 0 && state.frame.y > 0 && state.frame.width < sample.width && state.frame.height < sample.height, state);
      report("questions.file-facts-visible", state.items.length === 1 && state.items[0].name === "Alpha.txt" && state.items[0].details.startsWith("20 B, "), state);
      var safe = state.controls.find(c => c.name === "Change name"), confirm = state.controls.find(c => c.name === "Replace");
      report("questions.buttons-share-row", safe.x >= confirm.x + confirm.width && Math.abs(safe.y + safe.height / 2 - confirm.y - confirm.height / 2) < .5 && safe.x + safe.width <= state.frame.x + state.frame.width, state);
      sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      same("questions.Tab-contained", sample.contentItem.Window.activeFocusItem.Accessible.name, "Change name");
      sample.input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
    });
    step(() => sample.field.activeFocus, function () {
      same("questions.Enter-safe-and-exact-return", [sample.answers, sample.field.text, sample.field.selectionStart, sample.field.selectionEnd], [["safe"], "Keep this name", 0, 4]);
      sample.opener.forceActiveFocus();
    });
    step(() => sample.opener.activeFocus, function () {
      sample.input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
    });
    step(() => sample.question.activeFocus, function () {
      sample.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
    });
    step(() => sample.opener.activeFocus, function () {
      same("questions.Escape-safe-and-button-return", sample.answers, ["safe", "safe"]);
      sample.question.title = "Replace " + "VeryLongName".repeat(25) + ".txt?";
      sample.question.safeLabel = "Back";
      sample.question.applyAllLabel = "Apply to all (3 files)";
      sample.question.questionIdentity = "batch-one";
      sample.questionOpen = true;
    });
    step(() => sample.question.activeFocus, function () {
      var title = sample.question.snapshot(sample.contentItem);
      report("questions.title-two-lines-elided", title.titleLines === 2 && title.titleTruncated, title);
      same("questions.batch-off-default", [sample.question.snapshot(sample.contentItem).applyAll, sample.contentItem.Window.activeFocusItem.Accessible.name], [false, "Back"]);
      sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      same("questions.batch-toggle-reachable", sample.contentItem.Window.activeFocusItem.Accessible.name, "Apply to all (3 files)");
      sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
      same("questions.batch-toggle-on", sample.question.snapshot(sample.contentItem).applyAll, true);
      checkCheckboxFocus("questions.checkbox-focus-box-only", sample.contentItem.Window.activeFocusItem);
      sample.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
    });
    step(() => sample.opener.activeFocus, function () {
      sample.questionOpen = true;
    });
    step(() => sample.question.activeFocus, function () {
      same("questions.reopen-forgets-toggle", sample.question.snapshot(sample.contentItem).applyAll, false);
      sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
      sample.question.questionIdentity = "batch-two";
      same("questions.new-target-forgets-toggle", sample.question.snapshot(sample.contentItem).applyAll, false);
      sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
      sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      sample.input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
    });
    step(() => sample.opener.activeFocus, function () {
      same("questions.confirm-callback", sample.answers, ["safe", "safe", "safe", "all"]);
      questionSample.active = false;
      gc();
    });
  }
  Loader {
    id: previewSample
    active: false
    sourceComponent: FloatingWindow {
      id: samplePreviewWindow
      visible: true
      // The window keeps one size: a late answer of the compositor to an earlier
      // size would undo a resize. Tests resize the area instead.
      implicitWidth: 800
      implicitHeight: 601
      minimumSize: Qt.size(implicitWidth, implicitHeight)
      maximumSize: minimumSize
      property real areaHeight: 600
      property alias pane: samplePreview
      property alias service: samplePreviewData
      property alias field: previewName.inputItem
      property alias opener: previewOpener
      property alias input: previewInput
      property int moves: 0
      property string fileName: "small.txt"
      FilePreview {
        id: samplePreviewData
        item: samplePreview.opened ? {
                                       name: "small.txt",
                                       path: root.aux + "/previews/small.txt",
                                       size: 14,
                                       modified: 1000
                                     } : null
      }
        ColumnLayout {
          width: parent.width
          height: samplePreviewWindow.areaHeight
          ChooserTextField {
            id: previewName
            Layout.fillWidth: true
            Layout.maximumHeight: fieldHeight
            accessibleName: "Preview outside field"
            text: "outside"
          }
          Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            FileQuickLook {
              id: samplePreview
              anchors.fill: parent
              // Name geometry must not change the loaded fixture's media type.
              preview: QtObject {
                readonly property var item: samplePreviewData.item ? Object.assign({}, samplePreviewData.item, {
                                                                                     name: samplePreviewWindow.fileName
                                                                                   }) : null
                readonly property string kind: samplePreviewData.kind
                readonly property string path: samplePreviewData.path
                readonly property string status: samplePreviewData.status
                readonly property string text: samplePreviewData.text
                readonly property bool truncated: samplePreviewData.truncated
                readonly property bool pdfAvailable: samplePreviewData.pdfAvailable
                readonly property string errorText: samplePreviewData.errorText
              }
              cursor: 0
              count: 3
              keyFocusOwner: previewOpener
              onMoveRequested: delta => samplePreviewWindow.moves += delta
              onCloseRequested: close(true)
            }
          }
          ChooserButton {
            id: previewOpener
            text: "Preview file"
            onClicked: samplePreview.openFrom(Qt.rect(0, 0, 80, 60))
          }
        }
        Item {
          TestEvent {
            id: previewInput
          }
        }
      }
    }
    function buildPreviewFrameTests() {
      var sample;
      var firstMediaHeight;
      var videoOutputs;
      function reportPreviewCenterline(name) {
        var state = sample.pane.snapshot(sample.contentItem);
        var media = state.mediaFrame;
        report(name, state.controls.filter(c => c.name === "Previous" || c.name === "Next").every(c => Math.abs(c.y + c.height / 2 - media.y - media.height / 2) < .5), state);
      }
      function nameLaidOut() {
        var state = sample.pane.snapshot(sample.contentItem);
        return state.nameFrame.width >= state.nameNaturalWidth;
      }
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        previewSample.active = true;
      });
      step(() => previewSample.item !== null && previewSample.item.contentItem.Window.active, function () {
        sample = previewSample.item;
        same("preview-frame.idle-before-open", [sample.service.item, sample.service.status, sample.pane.renderer], [null, "idle", null]);
        sample.pane.openFrom(Qt.rect(0, 0, 80, 60));
      });
      step(() => sample.service.status === "ready" && sample.pane.activeFocus && !sample.pane.expanding, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        report("preview-frame.details-and-ends", state.details.startsWith("TXT file, 14 B, ") && !state.previous && state.next && state.controls.some(c => c.name === "Back to list"), state);
        report("preview-frame.details-follow-name", Math.abs(state.factsFrame.x - state.nameFrame.x - state.nameFrame.width - Style.marginM) < 1 && Math.abs(state.nameFrame.width - state.nameNaturalWidth) < 1, state);
        sample.fileName = "Coast.png";
      });
      step(nameLaidOut, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        report("preview-frame.short-name-not-elided", !state.nameTruncated, state);
        sample.fileName = "Tide.mp4";
      });
      step(nameLaidOut, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        report("preview-frame.other-short-name-not-elided", !state.nameTruncated, state);
        sample.fileName = "Field notes.txt";
      });
      step(nameLaidOut, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        report("preview-frame.spaced-name-not-elided", !state.nameTruncated, state);
        reportPreviewCenterline("preview-frame.first-height-exact-centerline");
        firstMediaHeight = state.mediaFrame.height;
        sample.areaHeight += 1;
      });
      step(() => sample.pane.snapshot(sample.contentItem).mediaFrame.height !== firstMediaHeight, function () {
        reportPreviewCenterline("preview-frame.opposite-parity-exact-centerline");
        for (var i = 0; i < 8 && !sample.field.activeFocus; i++)
          sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
        report("preview-frame.Tab-leaves-preview", sample.field.activeFocus, sample.contentItem.Window.activeFocusItem.Accessible.name);
        sample.input.keyClick(Qt.Key_Left, Qt.NoModifier, 0);
        same("preview-frame.outside-arrows-not-navigation", sample.moves, 0);
        sample.pane.updateContext("filter");
      });
      step(() => !sample.pane.opened && sample.pane.renderer === null && sample.service.status === "idle", function () {
        same("preview-frame.filter-keeps-outside-focus", sample.field.activeFocus, true);
        same("preview-frame.close-releases-text", [sample.service.item, sample.service.text], [null, ""]);
        sample.pane.cursor = 2;
        sample.pane.openFrom(Qt.rect(0, 0, 80, 60));
      });
      step(() => sample.pane.activeFocus && !sample.pane.expanding, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        same("preview-frame.last-end", [state.previous, state.next], [true, false]);
        sample.pane.updateContext("listing");
        same("preview-frame.live-row-retained", sample.pane.opened, true);
        sample.fileName = "long-name".repeat(30) + ".txt";
      });
      step(() => sample.pane.snapshot(sample.contentItem).nameTruncated, function () {
        var state = sample.pane.snapshot(sample.contentItem);
        report("preview-frame.long-name-yields-to-details", state.factsFrame.width > 0 && state.nameFrame.x + state.nameFrame.width <= state.factsFrame.x && state.factsFrame.x + state.factsFrame.width <= state.controls.find(c => c.name === "Back to list").x, state);
        sample.pane.close(true);
      });
      step(() => sample.opener.activeFocus, function () {
        same("preview-frame.explicit-close-returns", sample.pane.opened, false);
        sample.pane.openFrom(Qt.rect(0, 0, 80, 60));
      });
      step(() => sample.pane.activeFocus, function () {
        sample.pane.updateContext("navigation");
      });
      step(() => !sample.pane.opened && sample.service.status === "idle", function () {
        report("preview-frame.navigation-closes", sample.pane.renderer === null, sample.pane.renderer);
        videoOutputs = [];
        sample.pane.playback.videoOutputChanged.connect(() => videoOutputs.push(sample.pane.playback.videoOutput));
        sample.service.item = {
          name: "failed.png",
          path: root.aux + "/previews/failed.png"
        };
        sample.pane.openFrom(Qt.rect(0, 0, 80, 60));
      });
      step(() => sample.pane.renderer !== null, function () {
        // The next kind is known before the view for it replaces this one.
        sample.service.item = {
          name: "marks.mp4",
          path: root.aux + "/previews/marks.mp4"
        };
      });
      step(() => !!sample.pane.playback.videoOutput, function () {
        report("preview-frame.player-gets-only-real-outputs", videoOutputs.length > 0 && videoOutputs.every(output => output !== undefined), videoOutputs.map(output => typeof output));
        previewSample.active = false;
        gc();
      });
    }
    Loader {
      id: barSample
      active: false
      sourceComponent: FloatingWindow {
        id: sampleBarWindow
        visible: true
        // One size as well; tests resize the area.
        implicitWidth: 1000
        implicitHeight: 600
        minimumSize: Qt.size(implicitWidth, implicitHeight)
        maximumSize: minimumSize
        property real areaWidth: 1000
        property real areaHeight: 480
        property alias footer: sampleFooter
        property alias header: sampleHeader
        property alias optionsBand: sampleOptions
        property alias input: barInput
        property real viewBoundsHeight: areaHeight
        property real minimumListingHeight: 0
        Item {
          id: viewBounds
          width: sampleBarWindow.areaWidth
          height: sampleBarWindow.viewBoundsHeight
        }
        ColumnLayout {
          width: sampleBarWindow.areaWidth
          height: sampleBarWindow.areaHeight
          FileChooserHeader {
            id: sampleHeader
            popupBounds: viewBounds
            Layout.fillWidth: true
            request: root.request
            narrow: sampleFooter.narrow
            homePath: root.base
            editFilter: query => root.request.filterText = query
            clearFilters: root.request.clearFilters
            onListingFocusRequested: sampleFooter.focusName()
          }
          Item {
            Layout.fillHeight: true
            Layout.minimumHeight: sampleBarWindow.minimumListingHeight
          }
          FileAppOptions {
            id: sampleOptions
            Layout.fillWidth: true
            request: root.request
            visible: root.request.choices.length > 0
          }
          FileChooserFooter {
            id: sampleFooter
            Layout.fillWidth: true
            Layout.margins: Style.marginL
            request: root.request
            completionBounds: parent
          }
        }
        Item {
          TestEvent {
            id: barInput
          }
        }
      }
    }
    function buildBarTests() {
      var sample, name, before, retainedName, wideMinimum, narrowMinimum;
      var longLabel = "Keep " + "metadata ".repeat(40);
      var choices = [["enabled", longLabel, [], "true"]].concat(Array.from({
                                                                             length: 6
                                                                           }, (_, i) => ["quality" + i, "Image quality " + i, [["one", "Original"], ["two", "Compact"]], "one"]));
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        createRequest("save", {
                        current_folder: PortalPaths.encodeBytePath(base).bytes,
                        current_name: "draft.txt",
                        filters: [["Text", [[0, "*.txt"]]]],
                        choices: choices
                      });
      });
      step(requestReady, function () {
        barSample.active = true;
      });
      step(() => barSample.item !== null && BarLayoutCases.nativeSizeReady(barSample.item) && barSample.item.footer.width > 0, function () {
        sample = barSample.item;
        sample.footer.focusName();
      });
      step(() => sample.footer.nameFocused && sample.contentItem.Window.active, function () {
        same("bar.focus-save-stem", sample.footer.nameSelection, [0, 5]);
        var controls = sample.footer.controlGeometry();
        report("bar.control-centerline", Math.max(...controls.map(c => c.center)) - Math.min(...controls.map(c => c.center)) < .5, controls);
        report("bar.control-no-overlap", controls.every((c, i) => i === 0 || controls[i - 1].x + controls[i - 1].width <= c.x + .5), controls);
        name = sample.footer.nameState(sample.contentItem);
        report("bar.funnel-slot-padding", name.filter && name.field.trailingRight < name.field.x + name.field.width && name.field.textRight < name.field.trailingLeft, name);
        same("bar.name-state", [name.text, name.summary, name.completionOpen], ["draft.txt", "", false]);
        retainedName = sample.footer.nameFocusTarget;
        wideMinimum = sample.header.wideMinimumWidth;
        narrowMinimum = sample.header.narrowMinimumWidth;
        sample.footer.narrow = true;
        sample.areaWidth = 560;
      });
      step(() => sample.footer.narrow && sample.footer.controlGeometry().slice(-1)[0].y > 0, function () {
        var controls = sample.footer.controlGeometry(), rows = [controls.slice(0, 2), controls.slice(2)];
        report("narrow.footer-two-aligned-rows", rows.every(row => Math.max(...row.map(c => c.center)) - Math.min(...row.map(c => c.center)) < .5) && controls[0].y + controls[0].height <= controls[controls.length - 1].y + .5, controls);
        report("narrow.footer-retains-field-focus-text-selection", sample.footer.nameFocusTarget === retainedName && sample.footer.nameFocused && sample.footer.nameState(sample.contentItem).text === "draft.txt" && JSON.stringify(sample.footer.nameSelection) === "[0,5]", sample.footer.nameState(sample.contentItem));
        same("narrow.header-contract-independent-of-layout", [sample.header.wideMinimumWidth, sample.header.narrowMinimumWidth], [wideMinimum, narrowMinimum]);
        report("narrow.header-measured-minimum", narrowMinimum > 0 && narrowMinimum <= sample.header.width, {
                 minimum: narrowMinimum,
                 width: sample.header.width
               });
        same("narrow.sidebar-button-names-target", sample.header.controlGeometry().find(c => c.name === "Expand sidebar")?.iconOnly, true);
        sample.header.focusFilter();
      });
      step(() => sample.header.filterState().focused, function () {
        same("narrow.filter-field-replaces-path", sample.header.controlGeometry().some(c => c.name === "Edit location"), false);
        sample.input.keyClick(Qt.Key_M, Qt.NoModifier, 0);
      });
      step(() => sample.header.filterState().text === "m", function () {
        sample.footer.narrow = false;
        sample.areaWidth = 1000;
      });
      step(() => !sample.header.narrow && sample.header.filterState().focused, function () {
        same("narrow.filter-resize-keeps-text", sample.header.filterState().text, "m");
        sample.footer.narrow = true;
        sample.areaWidth = 560;
      });
      step(() => sample.header.narrow && sample.header.filterState().focused, function () {
        sample.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        same("narrow.filter-Escape-returns-icon", [sample.header.filterState().text, sample.contentItem.Window.activeFocusItem.Accessible.name], ["", "Filter names"]);
        sample.footer.focusName();
      });
      step(() => !sample.header.filterState().visible, function () {
        same("narrow.filter-empty-blur-collapses", sample.header.filterState().visible, false);
        sample.footer.narrow = false;
        sample.areaWidth = 620;
      });
      step(() => sample.optionsBand.width < 650 && sample.optionsBand.height > 0, function () {
        var groups = sample.optionsBand.controlGeometry();
        report("bar.options-wrap-contained", groups.length === 8 && new Set(groups.map(c => c.y)).size > 1 && groups.every(c => c.x >= 0 && c.x + c.width <= sample.optionsBand.width + .5), groups);
        report("bar.options-values-fit", sample.optionsBand.choiceValuesFit(), groups);
        // Locate a public control, never its label/checkbox internals.
        var queue = [sample.optionsBand], toggle = null;
        while (queue.length && !toggle) {
          var item = queue.shift();
          if (item.Accessible.role === Accessible.CheckBox && item.Accessible.name === longLabel)
            toggle = item;
          queue.push(...Array.from(item.children || []));
        }
        report("bar.checkbox-found", toggle !== null, {});
        if (toggle) {
          report("bar.checkbox-elides-one-control", toggle.labelElided && toggle.Accessible.name === longLabel, {});
          before = root.request.choiceValues.enabled;
          sample.input.mouseClick(toggle, 2, toggle.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
          same("bar.checkbox-label-click", root.request.choiceValues.enabled, before === "true" ? "false" : "true");
          sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
          same("bar.checkbox-key-toggle", root.request.choiceValues.enabled, before);
          checkCheckboxFocus("bar.checkbox-focus-box-only", toggle);
        }
        sample.footer.focusName();
        sample.footer.nameFocusTarget.selectAll();
        sample.input.keyClick(Qt.Key_I, Qt.NoModifier, 0);
      });
      step(() => sample.footer.completionOpen, function () {
        name = sample.footer.nameState(sample.contentItem);
        report("bar.completion-upwards-contained", name.completionRows.length > 0 && name.completionRows.every(row => row.y >= 0 && row.y + row.height <= name.field.y + .5), name);
        sample.footer.dismissCompletion();
        same("bar.dismiss-completion", sample.footer.completionOpen, false);
        barSample.active = false;
        gc();
        request.cancel();
        createRequest("open", {
                        current_folder: PortalPaths.encodeBytePath(base).bytes,
                        multiple: true
                      });
      });
      step(requestReady, function () {
        barSample.active = true;
        request.selection.click(request.browser.indexOfPath(base + "/item2.txt"), Qt.NoModifier);
        request.selection.click(request.browser.indexOfPath(base + "/Alpha.txt"), Qt.ControlModifier);
      });
      step(() => barSample.item !== null && barSample.item.footer.summary.count === 2, function () {
        sample = barSample.item;
        name = sample.footer.nameState(sample.contentItem);
        same("bar.summary-selected-bytes", sample.footer.summary, {
               count: 2,
               bytes: 50
             });
        report("bar.summary-slot-padding", name.summary === sample.footer.selectionText() && name.summary !== "" && name.field.trailingRight < name.field.x + name.field.width && name.field.textRight < name.field.trailingLeft, name);
        same("bar.open-no-funnel", name.filter, false);
        var openControls = sample.footer.controlGeometry();
        var openName = openControls.find(c => c.name === "File name");
        var openCancel = openControls.find(c => c.name === "Cancel");
        report("bar.name-takes-free-width", Math.abs(openCancel.x - openName.x - openName.width - Style.marginM) < 1, openControls);
        before = openControls;
        sample.footer.request = Object.assign({}, root.request, {
                                                busy: true,
                                                browser: root.request.browser,
                                                selection: root.request.selection,
                                                options: root.request.options,
                                                method: "open",
                                                acceptLabel: root.request.acceptLabel
                                              });
      });
      step(() => true, function () {
        same("bar.busy-keeps-action-geometry", sample.footer.controlGeometry(), before);
        var busyLabels = sample.footer.labelState();
        report("bar.busy-hides-and-disables-accept", !busyLabels.acceptVisible && !busyLabels.acceptEnabled, busyLabels);
        sample.footer.request = root.request;
        sample.footer.focusName();
        same("bar.focus-open-keeps-selection", request.selection.selectedPaths.length, 2);
        barSample.active = false;
        gc();
        request.cancel();
        createRequest("open", {
                        current_folder: PortalPaths.encodeBytePath(aux + "/listing").bytes,
                        directory: true
                      });
      });
      step(requestReady, function () {
        request.browser.showHidden = false;
        barSample.active = true;
      });
      step(() => requestReady() && barSample.item !== null && request.browser.excludedCount === 10, function () {
        sample = barSample.item;
        same("bar.folder-listing-only", Array.from({
                                                     length: request.browser.count
                                                   }, (_, i) => request.browser.entry(i).name), ["a", "alias", "b", "same-a"]);
        same("bar.folder-current-display", sample.footer.nameState(sample.contentItem).text, "listing");
        same("bar.folder-label", sample.footer.nameFocusTarget.Accessible.name, "Folder");
        report("bar.folder-type-hidden", !sample.footer.controlGeometry().some(c => c.name === "File type"), sample.footer.controlGeometry());
        request.selection.click(request.browser.indexOfPath(aux + "/listing/b"), Qt.NoModifier);
        same("bar.folder-selected-display", sample.footer.nameState(sample.contentItem).text, "b");
        same("bar.folder-no-early-reply", responses, []);
        request.cancel();
        barSample.active = false;
        gc();
        createRequest("saveFiles", {
                        current_folder: PortalPaths.encodeBytePath(base).bytes,
                        files: [PortalPaths.encodeBytePath("fresh-bar.txt").bytes]
                      });
      });
      step(requestReady, function () {
        barSample.active = true;
      });
      step(() => barSample.item !== null, function () {
        sample = barSample.item;
        report("bar.saveFiles-readonly-folder", request.folderMode && request.browser.foldersOnly && sample.footer.nameFocusTarget.readOnly && sample.footer.nameState(sample.contentItem).text === "fixtures", sample.footer.nameState(sample.contentItem));
        sample.footer.focusName();
        same("bar.saveFiles-no-completion", sample.footer.nameState(sample.contentItem).suggestions, []);
        barSample.active = false;
        gc();
        request.cancel();
      });
    }
    Loader {
      id: scrollGeometrySample
      active: false
      sourceComponent: FloatingWindow {
        id: geometryWindow
        visible: true
        implicitWidth: 320
        implicitHeight: 240
        minimumSize: Qt.size(implicitWidth, implicitHeight)
        maximumSize: minimumSize
        property alias viewport: geometryScroll
        property alias target: geometryTarget
        property real viewportHeight: 160
        property real spacerHeight: 300
        property real targetHeight: 40
        function focusedGeometry() {
          var rect = geometryTarget.mapToItem(geometryScroll, 0, 0, geometryTarget.width, geometryTarget.height);
          return {
            focused: geometryTarget.activeFocus,
            y: rect.y,
            height: rect.height,
            viewportHeight: geometryScroll.availableHeight,
            contentY: geometryScroll.contentItem.contentY
          };
        }
        ChooserScrollView {
          id: geometryScroll
          width: 300
          height: geometryWindow.viewportHeight
          contentHeight: geometryColumn.height
          Column {
            id: geometryColumn
            width: geometryScroll.availableWidth
            Item {
              width: 1
              height: geometryWindow.spacerHeight
            }
            ChooserButton {
              id: geometryTarget
              width: 180
              height: geometryWindow.targetHeight
              text: "Focused geometry target"
            }
          }
        }
      }
    }
    function buildScrollGeometryTests() {
      var sample;
      function reportContained(name) {
        var g = sample.focusedGeometry();
        report("scroll-focus." + name, g.focused && g.contentY > 0 && g.y >= -.5 && g.y + g.height <= g.viewportHeight + .5, g);
      }
      step(() => true, function () {
        scrollGeometrySample.active = true;
      });
      step(() => scrollGeometrySample.item !== null, function () {
        sample = scrollGeometrySample.item;
        sample.target.forceActiveFocus();
      });
      step(() => sample.target.activeFocus, function () {
        reportContained("initial");
        sample.viewportHeight = 100;
      });
      step(() => sample.viewport.height === 100, function () {
        reportContained("viewport-resized");
        sample.spacerHeight = 360;
      });
      step(() => sample.viewport.contentHeight === 400, function () {
        reportContained("content-resized");
        sample.targetHeight = 60;
      });
      step(() => sample.target.height === 60, function () {
        reportContained("target-resized");
        // The queued reveal belongs to the viewport, not Qt's global call queue.
        // Trigger all resize paths and unload in that same turn. The runner's
        // unchanged error-line gate observes any call into the retired context.
        sample.viewportHeight = 90;
        sample.spacerHeight = 400;
        sample.targetHeight = 70;
        scrollGeometrySample.active = false;
        gc();
      });
      step(() => scrollGeometrySample.item === null, function () {
        same("scroll-focus.unload-after-resize", scrollGeometrySample.item, null);
      });
    }
    function buildSmallBarTests() {
      var sample, scale, label = "Accept " + "long ".repeat(40);
      var type = "Type " + "long ".repeat(40), suffix = "extension".repeat(20);
      var choices = Array.from({
                                 length: 40
                               }, (_, i) => ["option" + i, "Option " + i + " " + "long ".repeat(40), [], "true"]);
      function findChoice(name) {
        var queue = [sample.optionsBand];
        while (queue.length) {
          var item = queue.shift();
          if (item.Accessible.name === name)
            return item;
          queue.push(...Array.from(item.children || []));
        }
        return null;
      }
      step(() => true, function () {
        scale = Settings.data.general.scaleRatio;
        Settings.data.general.scaleRatio = 1.2;
        createRequest("save", {
                        current_folder: PortalPaths.encodeBytePath(base).bytes,
                        current_name: "n".repeat(200),
                        accept_label: "Save",
                        filters: [[type, [[0, "*." + suffix]]]],
                        choices: choices
                      });
      });
      step(requestReady, function () {
        barSample.active = true;
      });
      step(() => barSample.item !== null && BarLayoutCases.nativeSizeReady(barSample.item) && Style.uiScaleRatio === 1.2, function () {
        sample = barSample.item;
        sample.areaWidth = 800;
        sample.areaHeight = 600;
        sample.footer.narrow = true;
        sample.minimumListingHeight = 300;
        request.browser.showHidden = false;
      });
      step(() => sample.footer.width === sample.areaWidth - 2 * Style.marginL && sample.optionsBand.height > 0, function () {
        var labels = sample.footer.labelState(), rows = sample.footer.controlGeometry();
        report("small-bar.type-extension-yield-before-accept", labels.type === type && labels.typeElided && labels.extensionElided && !labels.acceptElided, labels);
        report("small-bar.footer-contained", rows.every(c => c.x >= 0 && c.y >= 0 && c.x + c.width <= sample.footer.width + .5 && c.y + c.height <= sample.footer.height + .5), rows);
        report("small-bar.options-height-bounded", sample.optionsBand.height <= sample.areaHeight / 4 && sample.optionsBand.scrollState(sample.contentItem).contentHeight > sample.optionsBand.height, sample.optionsBand.scrollState(sample.contentItem));
        var footerPosition = sample.footer.mapToItem(sample.contentItem, 0, 0);
        report("small-bar.options-shrink-before-footer-overflow", sample.optionsBand.height < sample.optionsBand.implicitHeight && footerPosition.y + sample.footer.height <= sample.areaHeight + .5, {
                 band: sample.optionsBand.height,
                 natural: sample.optionsBand.implicitHeight,
                 footerBottom: footerPosition.y + sample.footer.height,
                 height: sample.areaHeight
               });
        var options = Object.assign({}, request.options, {
                                      accept_label: label
                                    });
        request.options = options;
        var last = findChoice(choices[choices.length - 1][1]);
        last.forceActiveFocus();
      });
      step(() => sample.footer.labelState().acceptElided, function () {
        same("small-bar.accept-keeps-full-name", sample.footer.labelState().accept, label);
        var last = findChoice(choices[choices.length - 1][1]), viewport = sample.optionsBand.scrollState(sample.contentItem);
        var p = last.mapToItem(sample.contentItem, 0, 0);
        viewport.focusedRect = {
          y: p.y,
          height: last.height,
          focused: last.activeFocus
        };
        report("small-bar.focus-scrolls-last-option", viewport.contentY > 0 && p.y >= viewport.y - .5 && p.y + last.height <= viewport.y + viewport.height + .5, viewport);
        sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
        same("small-bar.last-option-key-works", request.choiceValues.option39, "false");
        sample.input.mouseWheel(sample.optionsBand, 20, sample.optionsBand.height / 2, Qt.NoButton, Qt.NoModifier, 0, 120, 0);
      });
      step(() => true, function () {
        var last = findChoice(choices[choices.length - 1][1]), viewport = sample.optionsBand.scrollState(sample.contentItem);
        var p = last.mapToItem(sample.contentItem, 0, 0);
        report("small-bar.options-pointer-scroll", p.y + last.height > viewport.y + viewport.height, viewport);
        sample.viewBoundsHeight = sample.header.height + 100;
        sample.header.toggleViewOptions();
      });
      step(() => sample.header.viewOptionsOpen, function () {
        for (var i = 0; i < 12 && sample.contentItem.Window.activeFocusItem.Accessible.name !== "Show hidden files"; i++)
          sample.input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      });
      step(() => sample.contentItem.Window.activeFocusItem.Accessible.name === "Show hidden files", function () {
        var viewport = sample.header.viewScrollState(sample.contentItem);
        var hidden = sample.header.viewControls(sample.contentItem).find(c => c.name === "Show hidden files");
        report("small-bar.View-key-scroll-contained", viewport.contentY > 0 && hidden.y >= viewport.y - .5 && hidden.y + hidden.height <= viewport.y + viewport.height + .5, viewport);
        checkCheckboxFocus("View.checkbox-focus-box-only", sample.contentItem.Window.activeFocusItem);
        sample.input.keyClick(Qt.Key_Space, Qt.NoModifier, 0);
        same("small-bar.View-last-toggle-works", request.browser.showHidden, true);
        sample.input.mouseWheel(sample.contentItem, viewport.x + 20, viewport.y + viewport.height / 2, Qt.NoButton, Qt.NoModifier, 0, 120, 0);
      });
      step(() => true, function () {
        var viewport = sample.header.viewScrollState(sample.contentItem);
        var hidden = sample.header.viewControls(sample.contentItem).find(c => c.name === "Show hidden files");
        report("small-bar.View-pointer-scroll", hidden.y + hidden.height > viewport.y + viewport.height, viewport);
        sample.header.dismissViewOptions();
        barSample.active = false;
        gc();
        request.cancel();
        Settings.data.general.scaleRatio = scale;
      });
    }
    Loader {
      id: favoriteSample
      parent: favoriteWindow.contentItem
      active: false
      sourceComponent: FileFavorites {
        width: 190
        rows: []
        currentPath: root.base
        currentGroup: true
        canAdd: true
        editing: false
        loading: false
        add: () => root.favoriteActions.push("add")
        remove: path => root.favoriteActions.push(["remove", path])
        move: (path, direction) => root.favoriteActions.push(["move", path, direction])
        moveBefore: (path, before) => root.favoriteActions.push(["before", path, before])
        navigate: path => root.favoriteActions.push(["navigate", path])
        ensureVisible: item => {}
        focusFallback: () => {}
      }
    }
    function buildFavoriteTests() {
      var rows, headingHeight, firstRowY;
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        favoriteSample.active = true;
      });
      step(() => favoriteSample.item !== null, function () {
        var sample = favoriteSample.item;
        same("favorites.empty-add-heading", sample.snapshot(sample).heading, "Favorites");
        sample.addCurrent();
        same("favorites.add-callback", root.favoriteActions, ["add"]);
        sample.canAdd = false;
      });
      step(() => true, function () {
        var sample = favoriteSample.item;
        same("favorites.empty-no-add-hidden", [sample.visible, sample.snapshot(sample).heading], [false, ""]);
        rows = [
              {
                name: "One",
                path: root.base,
                kind: "bookmark"
              },
              {
                name: "Two",
                path: root.aux,
                kind: "bookmark"
              }
            ];
        sample.rows = rows;
        sample.canAdd = true;
      });
      step(() => favoriteSample.item.snapshot(favoriteSample.item).rows.length === 2, function () {
        var sample = favoriteSample.item, snapshot = sample.snapshot(sample);
        headingHeight = snapshot.headingHeight;
        firstRowY = snapshot.rows[0].y;
        sample.canAdd = false;
      });
      step(() => true, function () {
        var sample = favoriteSample.item, snapshot = sample.snapshot(sample);
        report("favorites.heading-stable-without-add", snapshot.headingHeight === headingHeight && snapshot.rows[0].y === firstRowY, snapshot);
        sample.canAdd = true;
      });
      step(() => true, function () {
        var sample = favoriteSample.item;
        same("favorites.populated-heading", sample.snapshot(sample).heading, "Favorites");
        same("favorites.current-one-row", sample.snapshot(sample).rows.map(row => row.selected), [true, false]);
        sample.currentGroup = false;
        same("favorites.other-group-wins", sample.currentIndex, -1);
        sample.startDrag(root.aux);
        sample.rows = rows.slice().reverse();
      });
      step(() => true, function () {
        var sample = favoriteSample.item;
        var snapshot = sample.snapshot(sample);
        report("favorites.heading-stable-during-drag", snapshot.headingHeight === headingHeight && snapshot.rows[0].y === firstRowY, snapshot);
        report("favorites.drag-retains-original-model", sample.displayRows === rows && sample.dragging, sample.snapshot(sample));
        sample.cancelDrag();
        same("favorites.cancel-no-edit", root.favoriteActions, ["add"]);
      });
      step(() => true, function () {
        var sample = favoriteSample.item;
        same("favorites.release-publishes-refreshed-rows", sample.snapshot(sample).rows.map(row => row.path), [root.aux, root.base]);
        sample.prepareFocus(root.base);
        sample.restorePlaceFocus();
      });
      step(() => favoriteWindow.contentItem.Window.activeFocusItem?.text === "One", function () {
        var sample = favoriteSample.item;
        sample.loading = true;
        favoriteInput.mouseClick(favoriteOutside, 10, 10, Qt.LeftButton, Qt.NoModifier, 0);
        favoriteInput.keyClick(Qt.Key_A, Qt.NoModifier, 0);
        sample.rows = sample.rows.slice();
        sample.loading = false;
      });
      step(() => true, function () {
        favoriteInput.keyClick(Qt.Key_B, Qt.NoModifier, 0);
        same("favorites.refresh-keeps-new-focus", [favoriteOutside.activeFocus, favoriteOutside.text], [true, "ab"]);
        var sample = favoriteSample.item;
        favoriteWindow.contentItem.forceActiveFocus();
        sample.prepareFocus(root.base);
        sample.restorePlaceFocus();
        sample.loading = true;
        sample.rows = sample.rows.slice();
        sample.loading = false;
      });
      step(() => true, function () {
        same("favorites.refresh-restores-lost-row", favoriteWindow.contentItem.Window.activeFocusItem?.text, "One");
        favoriteSample.active = false;
        gc();
      });
    }
    Loader {
      id: placeStyleSample
      parent: favoriteWindow.contentItem
      active: false
      sourceComponent: FilePlaceButton {
        width: 190
        text: "Place typography"
        NText {
          objectName: "typographyReference"
          visible: false
        }
      }
    }
    Loader {
      id: artworkBadgeSample
      active: false
      sourceComponent: FileEntryArtwork {
        width: 240
        height: 96
        name: "badge.mp4"
        path: "/unused-badge.mp4"
        directory: false
        modified: 0
        descriptor: FileTypes.artwork(name, false, path)
      }
    }
    FloatingWindow {
      id: artworkMarkWindow
      visible: markSample.active
      implicitWidth: 240
      implicitHeight: 96
    }
    Loader {
      id: markSample
      parent: artworkMarkWindow.contentItem
      active: false
      sourceComponent: FileEntryArtwork {
        width: 240
        height: 96
        name: "badge.mp4"
        path: "/unused-badge.mp4"
        directory: false
        modified: 0
        descriptor: FileTypes.artwork(name, false, path)
      }
    }
    Loader {
      id: emptyIconSample
      active: false
      sourceComponent: FileEmptyView {
        width: 400
        kind: "empty"
      }
    }
    function artworkMarks(expected, label) {
      var state = markSample.item.thumbnailState;
      same("artwork.marks-" + label, [state.playLoaded, state.warningLoaded], expected);
      report("artwork.state-" + label, state.ready === expected[0] && state.unavailable === expected[1], state);
      if (expected[1]) {
        same("artwork.warning-accessible-name-" + label, state.warningName, I18n.tr("widgets.file-picker.preview-unavailable"));
        same("artwork.warning-accessible-description-" + label, state.warningDescription, state.errorReason);
        report("artwork.warning-reason-" + label, !!state.warningDescription, state);
      }
    }
    function reuseArtwork(name, path) {
      var sample = markSample.item;
      sample.thumbnailActive = false;
      sample.name = name;
      sample.path = path;
      sample.thumbnailActive = true;
    }
    function buildArtworkMarkTests() {
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        markSample.active = true;
        reuseArtwork("plain.txt", root.base + "/Alpha.txt");
      });
      step(() => !!markSample.item && markSample.item.thumbnailState.source === "", function () {
        artworkMarks([false, false], "plain");
        reuseArtwork("video.mp4", root.aux + "/previews/marks.mp4");
      });
      step(() => markSample.item.thumbnailState.ready || markSample.item.previewUnavailable, function () {
        artworkMarks([true, false], "video");
        reuseArtwork("failed.png", root.aux + "/previews/failed.png");
      });
      step(() => markSample.item.previewUnavailable, function () {
        artworkMarks([false, true], "failed");
        reuseArtwork("reused.txt", root.base + "/Alpha.txt");
      });
      step(() => !markSample.item.previewUnavailable && markSample.item.thumbnailState.source === "", function () {
        artworkMarks([false, false], "reused-plain");
        reuseArtwork("video-again.mp4", root.aux + "/previews/marks.mp4");
      });
      step(() => markSample.item.thumbnailState.ready || markSample.item.previewUnavailable, function () {
        artworkMarks([true, false], "reused-video");
        reuseArtwork("failed-again.png", root.aux + "/previews/failed.png");
      });
      step(() => markSample.item.previewUnavailable, function () {
        artworkMarks([false, true], "reused-failed");
        markSample.active = false;
      });
    }
    function buildLookReviewTests() {
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        placeStyleSample.active = true;
        artworkBadgeSample.active = true;
        emptyIconSample.active = true;
      });
      step(() => placeStyleSample.item !== null && artworkBadgeSample.item !== null, function () {
        var place = placeStyleSample.item, style = place.textStyle;
        var reference = place.children.find(item => item.objectName === "typographyReference");
        report("places.unselected-keeps-text-family", style.family === reference.font.family && style.weight === Style.fontWeightSemiBold, style);
        place.selected = true;
        style = place.textStyle;
        report("places.selected-keeps-text-family", style.family === reference.font.family && style.weight === Style.fontWeightSemiBold, style);
        var frame = artworkBadgeSample.item.metrics;
        report("artwork.warning-on-icon-corner", Math.abs(frame.warning.x + frame.warning.width - frame.iconFrame.x - frame.iconFrame.width) < .5 && Math.abs(frame.warning.y + frame.warning.height - frame.iconFrame.y - frame.iconFrame.height) < .5 && frame.iconFrame.width === 96 && frame.iconFrame.x === 72, frame);
        artworkBadgeSample.active = false;
        gc();
        var icon = emptyIconSample.item.snapshot(emptyIconSample.item).icon;
        report("look.empty-icon-mock-size", icon.fileSize === icon.height && icon.height >= 24 * Style.uiScaleRatio && icon.height <= 36 * Style.uiScaleRatio, icon);
        emptyIconSample.active = false;
        gc();
      });
      for (let selected of [false, true]) {
        for (let hovered of [false, true]) {
          step(() => true, function () {
            var place = placeStyleSample.item;
            place.selected = selected;
            place.forceActiveFocus();
            favoriteInput.mouseMove(favoriteWindow.contentItem, hovered ? 50 : 210, hovered ? place.height / 2 : 200, 0, Qt.NoButton, Qt.NoModifier);
          });
          step(() => {
            var entry = placeStyleSample.item.children.find(item => item instanceof NSidebarEntry);
            var paint = entry.children.find(item => item.color !== undefined);
            var expected = selected ? AtmoColor.mOnPrimary : hovered ? AtmoColor.mOnHover : AtmoColor.mOnSurface;
            var fill = selected ? AtmoColor.mPrimary : hovered ? AtmoColor.mHover : Qt.rgba(0, 0, 0, 0);
            return entry.hovered === hovered && String(entry.foreground) === String(expected) && String(paint.color) === String(fill);
          }, function () {
            var place = placeStyleSample.item, entry = place.children.find(item => item instanceof NSidebarEntry);
            var paint = entry.children.find(item => item.color !== undefined);
            var ring = place.children.find(item => item.border !== undefined);
            var fill = selected ? AtmoColor.mPrimary : hovered ? AtmoColor.mHover : Qt.rgba(0, 0, 0, 0);
            var foreground = selected ? AtmoColor.mOnPrimary : hovered ? AtmoColor.mOnHover : AtmoColor.mOnSurface;
            report("places.entry-" + selected + "-" + hovered, String(paint.color) === String(fill) && String(entry.foreground) === String(foreground) && entry.filled === (selected || hovered) && place.height === entry.implicitHeight && place.activeFocus && ring.border.width === Style.borderM && String(ring.border.color) === String(entry.filled ? foreground :
                                                                                                                                                                                                                                                                                                                                                             AtmoColor.mPrimary),
                   {
                     fill: String(paint.color),
                     foreground: String(entry.foreground),
                     ring: String(ring.border.color),
                     height: place.height
                   });
          });
        }
      }
      step(() => true, function () {
        placeStyleSample.active = false;
        gc();
      });
    }
    Component {
      id: tooltipOwnerFactory
      Item {}
    }

    FilePreview {
      id: preview
    }
    readonly property alias locationPreview: preview
    Loader {
      id: locationPresentation
      active: false
      sourceComponent: FloatingWindow {
        visible: locationLook.opened
        implicitWidth: 900
        implicitHeight: 600
        property alias look: locationLook
        property alias artwork: locationArtwork
        FileQuickLook {
          id: locationLook
          anchors.fill: parent
          preview: root.locationPreview
        }
        FileEntryArtwork {
          id: locationArtwork
          width: 64
          height: 64
          name: preview.item?.name || ""
          path: preview.path
          directory: false
          modified: 0
          descriptor: FileTypes.artwork(name, false, path)
          thumbnailActive: locationLook.opened
        }
      }
    }
    FilePlayback {
      id: playback
    }

    Loader {
      id: chooserPresentation
      active: false
      sourceComponent: Item {
        readonly property var browser: presentationRequest.browser
        property alias window: presentationWindow
        property alias input: presentationInput
        FileRequest {
          id: presentationRequest
          options: ({
                      current_folder: PortalPaths.encodeBytePath(root.base).bytes
                    })
        }
        FileChooserWindow {
          id: presentationWindow
          request: presentationRequest
          screen: Quickshell.screens[0]
          Item {
            TestEvent {
              id: presentationInput
            }
          }
        }
      }
    }
    function buildCompletionLifetimeTests() {
      step(() => true, function () {
        same("completion.inactive-query", lifetimeCompletion._query, null);
        lifetimeCompletion.text = "al";
        lifetimeCompletion.basePath = root.base;
        lifetimeCompletion.showHidden = true;
        lifetimeCompletion.directoriesOnly = true;
        lifetimeCompletion.nameFilter = ["Text", [[0, "*.txt"]]];
        same("completion.inactive-inputs-unwatched", [lifetimeCompletion._query, lifetimeCompletion.busy, lifetimeCompletion.suggestions], [null, false, []]);
        lifetimeCompletion.active = true;
        same("completion.active-query", lifetimeCompletion._query, ["al", root.base, true, true, ["Text", [[0, "*.txt"]]], FileTypes.mimeLoading]);
        lifetimeCompletion.active = false;
        same("completion.inactive-query-clears", [lifetimeCompletion._query, lifetimeCompletion.busy, lifetimeCompletion.suggestions], [null, false, []]);
      });
      // Navigation can publish a new base path after Loader invalidates the
      // field's context, before its children are deleted. Inactive suggestions
      // must not observe that input or call into their invalid context.
      for (let i = 0; i < 60; i++) {
        step(() => Settings.isLoaded && I18n.isLoaded, function () {
          chooserPresentation.active = true;
        });
        step(() => listingReady(chooserPresentation.item?.browser), function () {
          chooserPresentation.item.browser.navigate(root.base + "/empty");
          chooserPresentation.active = false;
          gc();
          calls.enqueueWith(queueFirst, "completion-unload");
        });
        step(() => queueEvents.length > 0, function () {
          same("completion.unload-navigation-" + i, [chooserPresentation.active, queueEvents], [false, ["first:completion-unload"]]);
          queueEvents = [];
        });
      }
    }

    function presentationFeedback(window) {
      var queue = [window], seen = new Set();
      while (queue.length) {
        var item = queue.shift();
        if (!item || seen.has(item))
          continue;
        seen.add(item);
        if (typeof item.showTooltip === "function" && item.view === window.contentItem)
          return item;
        queue.push(...Array.from(item.data || []));
        if (item.contentItem)
          queue.push(item.contentItem);
      }
      return null;
    }
    function presentationObjects(window) {
      var queue = [window.contentItem], seen = new Set(), objects = [];
      while (queue.length) {
        var item = queue.shift();
        if (!item || seen.has(item))
          continue;
        seen.add(item);
        objects.push(item);
        queue.push(...Array.from(item.data || []), ...Array.from(item.children || []));
        if (item.contentItem)
          queue.push(item.contentItem);
        if (item.background)
          queue.push(item.background);
      }
      return objects;
    }
    function buildTranslucencyTests() {
      var sample, panel, rail, band, saved, beforeSize;
      function railPaint() {
        return rail.children.find(item => item.color !== undefined && item.radius !== undefined);
      }
      function checkBlur(name) {
        var blur = sample.BackgroundEffect.blurRegion;
        same("translucency.blur-" + name, blur ? [blur.x, blur.y, blur.width, blur.height, blur.radius] : null, [Math.round(panel.x), Math.round(panel.y), Math.round(panel.width), Math.round(panel.height), panel.radius]);
      }
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        saved = {
          opacity: Settings.data.ui.panelBackgroundOpacity,
          widgets: Settings.data.ui.translucentWidgets,
          card: Settings.data.ui.settingsPanelSideBarCardStyle,
          blur: Settings.data.general.enableBlurBehind,
          dark: Settings.data.colorSchemes.darkMode,
          performance: PowerProfileService.atmospheraPerformanceMode
        };
        Settings.data.ui.panelBackgroundOpacity = 0.65;
        Settings.data.ui.translucentWidgets = false;
        Settings.data.ui.settingsPanelSideBarCardStyle = true;
        Settings.data.general.enableBlurBehind = false;
        PowerProfileService.atmospheraPerformanceMode = false;
        chooserPresentation.active = true;
      });
      step(() => listingReady(chooserPresentation.item?.browser), function () {
        sample = chooserPresentation.item.window;
        var objects = presentationObjects(sample);
        panel = sample.contentItem.children.find(item => item.border !== undefined && item.radius !== undefined);
        rail = objects.find(item => item instanceof FilePlacesRail);
        band = objects.find(item => item instanceof FileAppOptions);
        saved.width = sample.request.viewSettings.dialogWidth;
        saved.height = sample.request.viewSettings.dialogHeight;
        same("translucency.blur-off", sample.BackgroundEffect.blurRegion, null);
        same("translucency.widgets-off", [railPaint().color.a, band.color.a], [1, 1]);
        Settings.data.ui.translucentWidgets = true;
        Settings.data.general.enableBlurBehind = true;
      });
      for (let dark of [true, false]) {
        step(() => true, function () {
          Settings.data.colorSchemes.darkMode = dark;
        });
        step(() => true, function () {
          var alpha = Style.effectivePanelOpacity, widgetAlpha = AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant).a;
          report("translucency.panel-" + (dark ? "dark" : "light"), Math.abs(panel.color.a - alpha) < 0.0001 && alpha < 1, {
                   actual: panel.color.a,
                   expected: alpha
                 });
          report("translucency.widgets-" + (dark ? "dark" : "light"), Math.abs(railPaint().color.a - widgetAlpha) < 0.0001 && Math.abs(band.color.a - widgetAlpha) < 0.0001 && widgetAlpha < 1, {
                   rail: railPaint().color.a,
                   band: band.color.a,
                   expected: widgetAlpha
                 });
        });
      }
      step(() => true, function () {
        checkBlur("initial");
        sample.requestedPanelPosition = Qt.point(15, 25);
      });
      step(() => panel.x === 15 && panel.y === 25, function () {
        checkBlur("moved");
        beforeSize = [panel.width, panel.height];
        sample.resizePanel(-40, -30);
      });
      step(() => true, function () {
        checkBlur("resized");
        report("translucency.resize-changed-panel", panel.width !== beforeSize[0] || panel.height !== beforeSize[1], [beforeSize, [panel.width, panel.height]]);
        PowerProfileService.atmospheraPerformanceMode = true;
      });
      step(() => true, function () {
        same("translucency.performance", [panel.color.a, railPaint().color.a, band.color.a], [1, 1, 1]);
        PowerProfileService.atmospheraPerformanceMode = false;
        sample.preferredPanelWidth = 560;
      });
      step(() => sample.narrow, function () {
        sample.togglePlaces();
      });
      step(() => sample.layoutGeometry().placesOpen, function () {
        same("translucency.popup-rail-no-second-layer", railPaint().color.a, 0);
        var objects = presentationObjects(sample);
        var popups = objects.filter(item => item.popupType !== undefined && item.background?.color !== undefined);
        report("translucency.popups-opaque", popups.length > 0 && popups.every(item => item.background.color.a === 1), popups.map(item => ({
          type: String(item),
          alpha: item.background.color.a
        })));
        var look = objects.find(item => item instanceof FileQuickLook);
        var sheet = look.children.find(item => item.color !== undefined && item.radius !== undefined);
        same("translucency.preview-opaque", sheet.color.a, 1);
        var questions = objects.filter(item => item instanceof FileQuestion);
        var cards = questions.map(item => item.children.find(child => child.objectName === "questionCard"));
        report("translucency.question-cards-opaque", cards.length === 2 && cards.every(item => item?.color.a === 1), cards.map(item => item?.color.a));
        var veils = questions.map(item => item.children.find(child => child.objectName === "questionVeil"));
        report("translucency.question-veils-unchanged", veils.length === 2 && veils.every(item => Math.abs(item?.color.a - 0.55) < 0.0001), veils.map(item => item?.color.a));
        sample.dismissPlaces();
        Settings.data.ui.panelBackgroundOpacity = saved.opacity;
        Settings.data.ui.translucentWidgets = saved.widgets;
        Settings.data.ui.settingsPanelSideBarCardStyle = saved.card;
        Settings.data.general.enableBlurBehind = saved.blur;
        Settings.data.colorSchemes.darkMode = saved.dark;
        PowerProfileService.atmospheraPerformanceMode = saved.performance;
        sample.request.viewSettings.setDialogSize(saved.width, saved.height);
        chooserPresentation.active = false;
        gc();
      });
    }
    function checkCheckboxFocus(name, control) {
      var row = Array.from(control.children).find(item => item.spacing !== undefined);
      var ring = Array.from(control.children).find(item => item.border !== undefined);
      if (!ring) {
        var checkbox = Array.from(row.children).find(item => item.checked !== undefined);
        ring = Array.from(checkbox.children).find(item => item.border !== undefined);
      }
      var label = Array.from(row.children).find(item => item.text !== undefined);
      var r = ring.mapToItem(control, 0, 0, ring.width, ring.height);
      var t = label.mapToItem(control, 0, 0, label.width, label.height);
      report(name, control.activeFocus && ring.border.width === Style.borderM && Math.abs(r.width - r.height) < .5 && r.x >= t.x + t.width && r.x + r.width <= control.width + .5, {
               ring: r,
               label: t,
               name: control.Accessible.name,
               checked: control.Accessible.checked
             });
    }
    function buildPresentationTests() {
      var sample, feedback, input, beforePlaces;
      function hoverTitle() {
        var g = sample.layoutGeometry(), t = sample.placesState().titleGeometry;
        input.mouseMove(sample.contentItem, g.x + t.x + t.width / 2, g.y + t.y + t.height / 2, 0, Qt.NoButton, Qt.NoModifier);
      }
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        chooserPresentation.active = true;
      });
      step(() => listingReady(chooserPresentation.item?.browser), function () {
        var browser = chooserPresentation.item.browser;
        same("browser.presentation-starts", [browser.currentPath, browser.count, browser.entryCount(), browser.entry(-1), browser.indexOfPath(root.base + "/missing")], [root.base, 5, 5, null, -1]);
        sample = chooserPresentation.item.window;
        var appearance = sample.layoutGeometry().appearance || {};
        report("look.panel-rounded-sidebar-and-outline", appearance.sidebarRadius === (appearance.sidebarCard ? Style.radiusM : 0) && appearance.inset >= appearance.border, appearance);
        var headings = sample.placesState().headingStyles || [];
        report("look.place-headings-share-style", headings.length >= 1 && headings.every(h => h.color === String(AtmoColor.mOnSurfaceVariant) && h.weight === Style.fontWeightSemiBold), headings);
        var children = sample.layoutGeometry().header.filter(c => c.kind === "children");
        report("look.path-separators-muted", children.length > 0 && children.every(c => c.color === String(AtmoColor.mOnSurfaceVariant)), children);
        var g = sample.layoutGeometry();
        feedback = presentationFeedback(sample);
        input = chooserPresentation.item.input;
        sample.request.options = Object.assign({}, sample.request.options, {
                                                 title: "Short title"
                                               });
        input.mouseMove(sample.contentItem, g.x + g.width / 2, g.y + g.height / 2, 0, Qt.NoButton, Qt.NoModifier);
      });
      step(() => !sample.placesState().titleGeometry.truncated, function () {
        hoverTitle();
      });
      step(() => true, function () {
        report("places.full-title-no-tooltip", feedback !== null && !feedback.hasTip, sample.placesState().titleGeometry);
        sample.request.options = Object.assign({}, sample.request.options, {
                                                 title: "Long chooser title ".repeat(20)
                                               });
        var g = sample.layoutGeometry();
        input.mouseMove(sample.contentItem, g.x + g.width / 2, g.y + g.height / 2, 0, Qt.NoButton, Qt.NoModifier);
      });
      step(() => sample.placesState().titleGeometry.truncated, function () {
        hoverTitle();
      });
      step(() => true, function () {
        report("places.elided-title-has-tooltip", feedback !== null && feedback.hasTip, sample.placesState().titleGeometry);
        var g = sample.layoutGeometry(), t = sample.placesState().titleGeometry;
        input.mousePress(sample.contentItem, g.x + t.x + t.width / 2, g.y + t.y + t.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
        report("overlay.drag-retires-all-tooltip-origins", feedback !== null && !feedback.hasTip && !feedback.current, {});
        input.mouseRelease(sample.contentItem, g.x + t.x + t.width / 2, g.y + t.y + t.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
        report("overlay.release-restores-tooltip-capability", feedback !== null && feedback.current, {});
        sample.preferredPanelWidth = 560;
      });
      step(() => sample.layoutGeometry().narrow, function () {
        sample.togglePlaces();
      });
      step(() => sample.layoutGeometry().placesOpen, function () {
        var g = sample.layoutGeometry(), p = g.placesPopup || {};
        var rowBottom = Math.max(...g.header.map(c => c.y + c.height));
        report("look.sidebar-popup-clears-row-and-footer", p.y >= rowBottom - .5 && p.y + p.height <= g.footerFrame.y - Style.marginL + .5, {
                 popup: p,
                 layout: g
               });
        report("look.sidebar-popup-surface", p.radius > 0 && p.border > 0 && p.padding > 0, p);
        sample.dismissPlaces();
      });
      for (let kind of ["delete", "replace"]) {
        step(() => true, function () {
          beforePlaces = sample.contentItem.Window.activeFocusItem;
          sample.togglePlaces();
        });
        step(() => sample.layoutGeometry().placesOpen && sample.contentItem.Window.activeFocusItem !== beforePlaces, function () {
          if (kind === "delete")
            sample.operations._pendingDelete = {
              paths: [root.base + "/Alpha.txt"],
              entries: [],
              items: [
                {
                  path: root.base + "/Alpha.txt",
                  name: "Alpha.txt"
                }
              ]
            };
          else
          sample.request._pendingReplace = root.base + "/Alpha.txt";
        });
        step(() => sample.questionState() !== null, function () {
          report("questions.sidebar-closed-" + kind, !sample.layoutGeometry().placesOpen && sample.contentItem.Window.activeFocusItem?.Accessible.name === (kind === "delete" ? "Cancel" : "Change name"), {
                   popup: sample.layoutGeometry().placesOpen,
                   focused: sample.contentItem.Window.activeFocusItem?.Accessible.name
                 });
          input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        });
        step(() => sample.questionState() === null, function () {
          report("questions.sidebar-return-" + kind, sample.contentItem.Window.activeFocusItem === beforePlaces, sample.contentItem.Window.activeFocusItem?.Accessible.name);
        });
      }
      step(() => true, function () {
        chooserPresentation.active = false;
        gc();
      });
      // Ready can unload its context immediately. Operation reconciliation must
      // not leave a delayed callback which tries to run in that destroyed context.
      for (let i = 0; i < 8; i++) {
        step(() => true, function () {
          chooserPresentation.active = true;
        });
        step(() => chooserPresentation.item?.browser.status === "ready", function () {
          same("operations.destroy-settled-" + i, chooserPresentation.item.browser.operations.busy, false);
          chooserPresentation.item.browser.navigate(root.base + "/empty");
          chooserPresentation.active = false;
          gc();
        });
      }
    }

    property var queueEvents: []
    property bool queueReentered: false
    property bool queueUnloadOnSettle: false
    Connections {
      target: chooserPresentation.item?.browser ?? null
      function onListingSettledChanged() {
        if (root.queueUnloadOnSettle && target.listingSettled) {
          root.queueUnloadOnSettle = false;
          chooserPresentation.active = false;
          gc();
          calls.enqueueWith(root.queueFirst, "barrier");
        }
      }
    }
    FileCallQueue {
      id: calls
    }
    FileCallQueue {
      id: errorBarrier
    }
    QtObject {
      id: entranceSource
      property int revision: 0
      property int observed: 0
      property FileCallQueue receiver: null
      onRevisionChanged: {
        observed++;
        receiver.enqueue(root.queueFirst);
        receiver.enqueueWith(root.queueFirst, "late");
      }
    }
    Loader {
      id: entranceOwner
      active: false
      sourceComponent: Item {
        Component.onCompleted: entranceSource.receiver = entranceCalls
        FileCallQueue {
          id: entranceCalls
        }
      }
    }
    function buildQueueEntranceTests() {
      for (let i = 0; i < 60; i++) {
        step(() => true, function () {
          entranceOwner.active = true;
          var before = entranceSource.observed;
          entranceOwner.active = false;
          gc();
          entranceSource.revision++;
          same("queue.entrance-after-unload-" + i, entranceSource.observed, before + 1);
          calls.enqueueWith(queueSecond, "entrance-barrier");
        });
        step(() => queueEvents.length > 0, function () {
          same("queue.entrance-dropped-" + i, queueEvents, ["second:entrance-barrier"]);
          queueEvents = [];
        });
      }
    }
    Loader {
      id: queuedOwner
      active: false
      sourceComponent: Item {
        property alias calls: ownedCalls
        FileCallQueue {
          id: ownedCalls
        }
        function record(value) {
          root.queueEvents = root.queueEvents.concat([value]);
        }
        function append(value) {
          record(value);
        }
        function unload() {
          queuedOwner.active = false;
          gc();
        }
      }
    }
    function queueFirst(value) {
      queueEvents = queueEvents.concat(["first:" + value]);
    }
    function queueSecond(value) {
      queueEvents = queueEvents.concat(["second:" + value]);
    }
    function queueAgain() {
      calls.enqueueWith(queueFirst, "next");
      queueReentered = queueEvents.length === 0;
      queueEvents = ["reentered"];
    }
    function queueThrow() {
      throw new Error("FileCallQueue intentional callback failure");
    }
    function buildQueueTests() {
      step(() => true, function () {
        calls.enqueue(null);
        calls.enqueueWith(null, "ignored");
        same("queue.empty-callback-ignored", [calls._pending, calls.running], [[], false]);
        calls.enqueue(queueThrow);
        calls.enqueueWith(queueFirst, "survived");
        errorBarrier.enqueueWith(queueSecond, "error-barrier");
      });
      step(() => queueEvents.includes("second:error-barrier"), function () {
        same("queue.independent-callbacks", queueEvents, ["first:survived", "second:error-barrier"]);
        queueEvents = [];
      });
      step(() => true, function () {
        calls.enqueueWith(queueFirst, "old");
        calls.enqueueWith(queueSecond, "middle");
        calls.enqueueWith(queueFirst, "new");
        same("queue.asynchronous", queueEvents, []);
      });
      step(() => queueEvents.length === 2, function () {
        same("queue.order-once-newest", queueEvents, ["second:middle", "first:new"]);
        queueEvents = [];
        calls.enqueue(queueAgain);
      });
      step(() => queueEvents.length === 2, function () {
        same("queue.reentrant-next-event", [queueReentered, queueEvents], [true, ["reentered", "first:next"]]);
        queueEvents = [];
        queuedOwner.active = true;
        queuedOwner.item.calls.enqueueWith(queuedOwner.item.append, "must not run");
        queuedOwner.active = false;
        gc();
        calls.enqueueWith(queueFirst, "barrier");
      });
      step(() => queueEvents.length > 0, function () {
        same("queue.dropped-on-unload", queueEvents, ["first:barrier"]);
        queueEvents = [];
        queuedOwner.active = true;
        queuedOwner.item.calls.enqueue(queuedOwner.item.unload);
        queuedOwner.item.calls.enqueueWith(queuedOwner.item.append, "must not run");
        calls.enqueueWith(queueFirst, "barrier");
      });
      step(() => queueEvents.length > 0, function () {
        same("queue.unload-during-drain", queueEvents, ["first:barrier"]);
        queueEvents = [];
      });
      for (let i = 0; i < 4; i++) {
        step(() => Settings.isLoaded && I18n.isLoaded, function () {
          chooserPresentation.active = true;
        });
        step(() => chooserPresentation.item?.browser.status === "ready", function () {
          var browser = chooserPresentation.item.browser;
          browser.refresh();
          browser._rowsChanged();
          browser._sourceStateChanged();
          chooserPresentation.active = false;
          gc();
          calls.enqueueWith(queueFirst, "barrier");
        });
        step(() => queueEvents.length > 0, function () {
          same("queue.browser-unload-" + i, queueEvents, ["first:barrier"]);
          queueEvents = [];
        });
      }
      step(() => true, function () {
        chooserPresentation.active = true;
      });
      step(() => chooserPresentation.item?.browser.status === "ready", function () {
        queueUnloadOnSettle = true;
        chooserPresentation.item.browser.navigate(root.base + "/empty");
      });
      step(() => queueEvents.length > 0, function () {
        same("queue.navigation-unload", [queueUnloadOnSettle, queueEvents], [false, ["first:barrier"]]);
        queueEvents = [];
      });
    }

    Loader {
      id: unloadViews
      active: false
      sourceComponent: FloatingWindow {
        visible: true
        implicitWidth: 900
        implicitHeight: 540
        property alias request: viewRequest
        property alias listing: viewListing
        property alias rail: viewRail
        property alias favorites: viewFavorites
        property alias menu: viewMenu
        FileRequest {
          id: viewRequest
          options: ({
                      current_folder: PortalPaths.encodeBytePath(root.base).bytes
                    })
        }
        FileListing {
          id: viewListing
          anchors.fill: parent
          request: viewRequest
          fileActions: viewRequest.browser.operations
        }
        FilePlacesRail {
          id: viewRail
          browser: viewRequest.browser
          titleRowHeight: Style.baseWidgetSize * 1.25 * Style.uiScaleRatio
        }
        FileFavorites {
          id: viewFavorites
          rows: FilePlaces.favorites
          currentPath: viewRequest.browser.currentPath
          currentGroup: true
          canAdd: false
          editing: false
          loading: false
          add: () => {}
          remove: path => {}
          move: (path, direction) => {}
          moveBefore: (path, before) => {}
          navigate: path => {}
          ensureVisible: item => {}
          focusFallback: () => {}
        }
        ChooserMenu {
          id: viewMenu
          entries: [
            {
              name: "parent",
              children: [
                {
                  name: "child"
                }
              ]
            }
          ]
        }
      }
    }
    function firstViewFile(request) {
      for (var i = 0; i < request.browser.count; i++) {
        if (!request.browser.entry(i).directory)
          return i;
      }
      return -1;
    }
    function viewFileEntry() {
      if (!unloadViews.item)
        return null;
      var view = unloadViews.item;
      var file = view.request.browser.entry(firstViewFile(view.request));
      return file ? view.listing.activeEntries(view.listing.activeView).find(item => item.path === file.path) ?? null : null;
    }
    function queueViewEvent(kind) {
      var view = unloadViews.item;
      var request = view.request;
      if (kind === "completion") {
        chooserPresentation.active = true;
        chooserPresentation.active = false;
        gc();
      } else if (kind === "window-replace") {
        chooserPresentation.active = true;
        chooserPresentation.item.window.editAfterReplace();
        chooserPresentation.active = false;
        gc();
      } else if (kind === "focus")
        view.listing.focusNavigation();
      else if (kind === "zoom")
        request.viewSettings.setZoom(request.viewSettings.zoom + 1);
      else if (kind === "mode")
        request.viewMode = request.viewMode === "grid" ? "list" : "grid";
      else if (kind === "history")
        request.browser.historyRestored({
                                          viewport: {
                                            mode: "list",
                                            x: 0,
                                            y: 0
                                          }
                                        });
      else if (kind === "create")
        request.browser.beginCreateFolder();
      else if (kind === "rename-cancel") {
        request.selection.click(firstViewFile(request), Qt.NoModifier);
        request.browser.operations.beginRename();
        same("queue.view-rename-started", request.browser.operations.renaming, true);
        request.browser.operations.cancelRename();
      } else if (kind === "rename-editor") {
        var entry = viewFileEntry();
        // Finish this delegate's normal asynchronous visual load before asking
        // for its synchronous editor, then unload in the editor's completed turn.
        var visual = Array.from(entry.children).find(item => item.asynchronous !== undefined);
        visual.asynchronous = false;
        request.selection.click(firstViewFile(request), Qt.NoModifier);
        request.browser.operations.beginRename();
        same("queue.view-editor-started", entry.renaming, true);
      } else if (kind === "cursor")
        request.selection.click(firstViewFile(request), Qt.NoModifier);
      else if (kind === "current-item")
        view.listing.activeView.currentItemChanged();
      else if (kind === "places-refreshed")
        view.favorites.rows = view.favorites.rows.slice();
      else if (kind === "places-menu") {
        view.favorites.editFavorite(view.rail, {
                                      path: root.base
                                    }, 0);
        view.favorites.dismissMenu();
      } else if (kind === "menu-forward") {
        view.menu.open();
        view.menu.activate(0);
      } else if (kind === "menu-back") {
        view.menu.open();
        view.menu.activate(0);
        view.menu.backOrClose();
      }
      unloadViews.active = false;
      gc();
      calls.enqueueWith(queueFirst, "view-barrier");
    }
    function buildViewUnloadTests() {
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
        unloadViews.active = true;
      });
      step(() => listingReady(unloadViews.item?.request.browser), function () {
        var view = unloadViews.item;
        view.listing.restoreViewport({
                                       x: 0,
                                       y: 0
                                     });
        same("queue.viewport-restored", [view.listing.activeView.contentX, view.listing.activeView.contentY], [view.listing.activeView.originX, view.listing.activeView.originY]);
        view.request.browser.beginCreateFolder();
        view.listing.focusFolderEditor();
        var editor = view.listing.folderEditorState();
        same("queue.folder-editor-selected", editor.selection, [0, editor.name.length]);
        unloadViews.active = false;
        gc();
      });
      for (let kind of ["completion", "window-replace", "focus", "zoom", "mode", "history", "create", "rename-cancel", "rename-editor", "cursor", "current-item", "places-refreshed", "places-menu", "menu-forward", "menu-back"]) {
        step(() => Settings.isLoaded && I18n.isLoaded, function () {
          unloadViews.active = true;
          if (kind === "completion")
            queueViewEvent(kind);
        });
        if (kind !== "completion") {
          step(() => listingReady(unloadViews.item?.request.browser) && (kind !== "rename-editor" || viewFileEntry() !== null), function () {
            queueViewEvent(kind);
          });
        }
        step(() => queueEvents.length > 0, function () {
          same("queue.view-unload-" + kind, queueEvents, ["first:view-barrier"]);
          queueEvents = [];
        });
      }
    }

    FileBrowser {
      id: fileBrowser
      filterText: root.browserQuery
    }
    property string browserQuery: ""
    property string embeddedQuery: ""
    property var embeddedActivations: []
    property int embeddedLocationAcceptances: 0
    property var folderApi: null
    PluginInstanceApi {
      id: embeddedApi
      base: root.folderApi
    }
    Loader {
      id: embeddedPresentation
      active: false
      sourceComponent: FloatingWindow {
        id: embeddedWindow
        readonly property string currentPath: browserLoader.item?.currentPath ?? ""
        readonly property string filterText: browserLoader.item?.filterText ?? ""
        readonly property bool active: browserLoader.Window.active
        readonly property string focusedControl: contentItem.Window.activeFocusItem?.Accessible.name ?? ""
        readonly property var browserControls: Array.from(browserLoader.item?.children ?? []).reduce((items, item) => items.concat(Array.from(item.children ?? [])), [])
        readonly property var header: browserControls.find(item => typeof item.pathState === "function") ?? null
        readonly property var listing: browserControls.find(item => typeof item.focusNavigation === "function") ?? null
        property alias input: input
        property int escapeCount: 0
        property int refreshCompletions: 0
        Connections {
          target: embeddedWindow.header?.request.browser ?? null
          function onNavigationFinished(navigation, ready) {
            if (navigation.refresh && ready)
              embeddedWindow.refreshCompletions++;
          }
        }
        function unloadBrowser() {
          focusSink.forceActiveFocus();
          browserLoader.active = false;
          gc();
        }
        visible: true
        implicitWidth: 900
        implicitHeight: 540
        Shortcut {
          sequence: "Escape"
          onActivated: embeddedWindow.escapeCount++
        }
        Loader {
          id: browserLoader
          anchors.fill: parent
          sourceComponent: embeddedApi.folderBrowser
          onLoaded: {
            item.rootPath = root.base;
            item.filterText = "item";
            item.viewMode = "list";
          }
        }
        Item {
          id: focusSink
          TestEvent {
            id: input
          }
        }
      }
    }
    FolderBrowserController {
      id: embedded
      startPath: root.base
      filterText: root.embeddedQuery
      onFileActivated: path => root.embeddedActivations.push(path)
      onLocationAccepted: root.embeddedLocationAcceptances++
    }
    FileCompletion {
      id: lifetimeCompletion
    }
    FileCompletion {
      id: pathCompletion
      basePath: root.base
    }
    Loader {
      id: breadcrumbHeader
      // The shell only constructs its UI after the native settings owner loads.
      active: Settings.isLoaded && I18n.isLoaded
      sourceComponent: FileChooserHeader {
        width: 1200
        request: ({
                    browser: fileBrowser,
                    viewMode: "grid",
                    viewSettings: breadcrumbViewSettings
                  })
      }
    }
    FileViewSettings {
      id: breadcrumbViewSettings
    }
    Loader {
      id: breadcrumbSample
      active: Settings.isLoaded && I18n.isLoaded
      sourceComponent: FileBreadcrumbs {
        width: 1200
        browser: ({
                    breadcrumbs: root.breadcrumbSegments,
                    showHidden: false
                  })
      }
    }
    property var breadcrumbSegments: [
      {
        name: "First",
        path: "/first"
      },
      {
        name: "A wider middle folder",
        path: "/first/middle"
      },
      {
        name: "Current folder",
        path: "/first/middle/current"
      }
    ]
    property real breadcrumbMinimum: 0
    FileSelection {
      id: selection
      browser: fileBrowser
      onSelectedPathsChanged: root.selectionChanges++
    }
    Component {
      id: requestFactory
      FileRequest {}
    }
    FileView {
      id: memoryView
      path: Settings.cacheDir + "filechooser.json"
      printErrors: false
    }
    FileView {
      id: appearingTarget
      path: root.aux + "/overwrite/appeared.txt"
      blockWrites: true
      printErrors: false
    }
    Connections {
      target: root.request
      function onBusyChanged() {
        if (root.request && root.request.appId === "unit.appearing" && root.appearingArmed && !root.appearedAfterCheck && !root.request.busy && !root.request.settled) {
          root.appearedAfterCheck = true;
          appearingTarget.setText("arrived before return\n");
        }
      }
    }
    Process {
      id: mutate
      property bool succeeded: false
      onRunningChanged: if (running)
                          succeeded = false
      onExited: (code, status) => succeeded = code === 0 && status === 0
      stdout: StdioCollector {
        id: mutateOutput
      }
    }
    readonly property bool mutationRunning: mutate.running
    readonly property bool mutationSucceeded: mutate.succeeded
    readonly property string operationFixture: Quickshell.env("FILECHOOSER_OPERATION_FIXTURE")
    readonly property string operationRoot: Quickshell.env("FILECHOOSER_OPERATION_ROOT")
    readonly property string operationData: Quickshell.env("XDG_DATA_HOME")
    function mutateFiles(code, args) {
      mutate.command = ["timeout", "5", "python3", "-c", code].concat(args);
      mutate.running = true;
    }
    function sampleWatchers() {
      mutate.command = ["timeout", "3", "python3", "-c", `
import os, pathlib
parent = pathlib.Path('/proc') / str(os.getppid())
pid = int((parent / 'stat').read_text().rsplit(')', 1)[1].split()[1])
proc = pathlib.Path('/proc') / str(pid)
assert (proc / 'exe').resolve().name in ('qs', 'quickshell')
count = 0
for info in (proc / 'fdinfo').iterdir():
    try: count += sum(line.startswith('inotify wd:') for line in info.read_text().splitlines())
    except FileNotFoundError: pass
print(count)
`];
      mutate.running = true;
    }
    function watcherSampleReady() {
      return !mutate.running && mutate.succeeded && Number.isSafeInteger(watcherCount());
    }
    function watcherCount() {
      var text = mutateOutput.text.trim();
      return mutate.succeeded && /^\d+$/.test(text) ? Number(text) : NaN;
    }

    function report(name, passed, actual) {
      Logger.i("FileChooserUnits", "FILECHOOSER_UNITS|" + JSON.stringify({
                                                                           "case": name,
                                                                           "pass": !!passed,
                                                                           "actual": actual
                                                                         }));
    }

    function names() {
      var result = [];
      for (var i = 0; i < fileBrowser.count; i++)
        result.push(fileBrowser.entry(i).name);
      return result;
    }

    function canonical(value) {
      if (Array.isArray(value))
        return value.map(canonical);
      if (value && typeof value === "object") {
        var sorted = {};
        for (var key of Object.keys(value).sort())
          sorted[key] = canonical(value[key]);
        return sorted;
      }
      return value;
    }

    function same(name, actual, expected) {
      // Normalize Qt sequence wrappers before comparing JSON objects by value.
      report(name, JSON.stringify(canonical(JSON.parse(JSON.stringify(actual)))) === JSON.stringify(canonical(JSON.parse(JSON.stringify(expected)))), actual);
    }

    function step(wait, run) {
      steps.push({
                   wait: wait,
                   run: run
                 });
    }
    function listingReady(browser) {
      return !!browser && browser.status === "ready" && browser.listingSettled;
    }
    function ready() {
      return listingReady(fileBrowser);
    }
    function requestReady() {
      return listingReady(request?.browser);
    }

    function embeddedReady() {
      return listingReady(embedded.browser);
    }

    function buildEmbeddedTests() {
      step(() => true, function () {
        folderApi = Service.createPluginAPI("unit-folder-browser", {}, null, {}, {}, {}, "en", Quickshell.shellDir);
        same("folder-browser.instance-api", [embeddedApi.folderBrowser !== null, embeddedApi.folderBrowser === folderApi.folderBrowser], [true, true]);
        embeddedPresentation.active = true;
      });
      step(() => embeddedPresentation.item?.currentPath === root.base, function () {
        same("folder-browser.presentation-starts", embeddedPresentation.item.currentPath, root.base);
      });
      step(() => embeddedPresentation.item.active, function () {
        const view = embeddedPresentation.item;
        same("folder-browser.view-closed-geometry", view.header.viewControls(view.contentItem), []);
        view.header.toggleViewOptions();
      });
      step(() => embeddedPresentation.item.header.viewOptionsOpen, function () {
        const view = embeddedPresentation.item;
        const controls = view.header.viewControls(view.contentItem);
        report("folder-browser.view-controls", ["Grid view", "Compact view", "List view", "Zoom", "Sort by", "Thumbnails", "Show hidden files"].every(name => controls.some(c => c.name === name)), controls);
        same("folder-browser.view-initial-focus", view.focusedControl, "List view");
        // Public popup toggle closes, and must not leave its controls in geometry.
        view.header.toggleViewOptions();
      });
      step(() => !embeddedPresentation.item.header.viewOptionsOpen, function () {
        const view = embeddedPresentation.item;
        same("folder-browser.view-toggle-focus-return", view.focusedControl, "View");
        same("folder-browser.view-hidden-geometry", view.header.viewControls(view.contentItem), []);
        view.header.toggleViewOptions();
      });
      step(() => embeddedPresentation.item.header.viewOptionsOpen, function () {
        const view = embeddedPresentation.item;
        view.header.dismissViewOptions();
        same("folder-browser.view-dismiss", [view.header.viewOptionsOpen, view.focusedControl, view.escapeCount], [false, "View", 0]);
        view.header.toggleViewOptions();
      });
      step(() => embeddedPresentation.item.header.viewOptionsOpen, function () {
        const view = embeddedPresentation.item;
        view.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        same("folder-browser.view-Escape", [view.header.viewOptionsOpen, view.focusedControl, view.escapeCount], [false, "View", 0]);
        view.header.editPath(root.base + "/");
        same("folder-browser.location-key-delivered", view.input.keyClick(Qt.Key_F, Qt.NoModifier, 0), true);
      });
      step(() => embeddedPresentation.item.header.pathState().completionOpen, function () {
        const view = embeddedPresentation.item;
        view.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        same("folder-browser.escape-dismisses-completion", [view.header.pathState().completionOpen, view.header.editing, view.escapeCount, view.currentPath], [false, true, 0, root.base]);
        view.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        same("folder-browser.escape-restores-listing", [view.header.editing, view.listing.navigationFocused, view.escapeCount, view.currentPath], [false, true, 0, root.base]);
        view.input.keyClick(Qt.Key_Escape, Qt.NoModifier, 0);
        same("folder-browser.escape-reaches-host", view.escapeCount, 1);
        view.header.editPath(root.base + "/folder");
        view.input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
      });
      step(() => embeddedPresentation.item.currentPath === root.base + "/folder" && !embeddedPresentation.item.header.editing, function () {
        same("folder-browser.return-submits-location", embeddedPresentation.item.currentPath, root.base + "/folder");
        embeddedPresentation.item.input.keyClick(Qt.Key_Left, Qt.AltModifier, 0);
      });
      step(() => embeddedPresentation.item.currentPath === root.base, function () {
        same("folder-browser.Alt-Left", embeddedPresentation.item.filterText, "item");
        embeddedPresentation.item.input.keyClick(Qt.Key_Right, Qt.AltModifier, 0);
      });
      step(() => embeddedPresentation.item.currentPath === root.base + "/folder", function () {
        same("folder-browser.Alt-Right", embeddedPresentation.item.filterText, "item");
        embeddedPresentation.item.input.keyClick(Qt.Key_Up, Qt.AltModifier, 0);
      });
      step(() => embeddedPresentation.item.currentPath === root.base, function () {
        same("folder-browser.Alt-Up", embeddedPresentation.item.filterText, "item");
        embeddedPresentation.item.refreshCompletions = 0;
        embeddedPresentation.item.input.keyClick(Qt.Key_F5, Qt.NoModifier, 0);
      });
      step(() => embeddedPresentation.item.refreshCompletions > 0, function () {
        const view = embeddedPresentation.item;
        same("folder-browser.F5", [view.currentPath, view.filterText], [root.base, "item"]);
        view.header.editPath(root.base + "/folder");
        view.input.keyClick(Qt.Key_Return, Qt.NoModifier, 0);
      });
      step(() => embeddedPresentation.item.currentPath === root.base + "/folder" && !embeddedPresentation.item.header.editing, function () {
        embeddedPresentation.item.header.navigateHome();
      });
      step(() => embeddedPresentation.item.currentPath === root.base && !embeddedPresentation.item.header.editing, function () {
        const view = embeddedPresentation.item;
        same("folder-browser.Home-keeps-own-filter", [view.currentPath, view.filterText], [root.base, "item"]);
        report("folder-browser.Home-and-View-present", ["Home folder", "View"].every(name => view.header.controlGeometry().some(c => c.name === name)), view.header.controlGeometry());
        embeddedPresentation.item.unloadBrowser();
      });
      step(() => embeddedPresentation.item.currentPath === "", function () {
        embeddedPresentation.active = false;
        gc();
      });
      step(embeddedReady, function () {
        same("folder-browser.start", embedded.browser.currentPath, base);
        embedded.activate(-1);
        embedded.activate(embedded.browser.indexOfPath(base + "/folder"));
      });
      step(embeddedReady, function () {
        same("folder-browser.directory-activation", [embedded.browser.currentPath, root.embeddedActivations], [base + "/folder", []]);
        root.embeddedQuery = "item";
        embedded.submitPath(aux + "/documents", "location");
      });
      step(() => root.embeddedLocationAcceptances === 1 && embeddedReady(), function () {
        same("folder-browser.location", [embedded.browser.currentPath, embedded.filterText, embedded.browser.count], [aux + "/documents", "item", 1]);
        embedded.activate(embedded.browser.indexOfPath(aux + "/documents/item.png"));
        same("folder-browser.file-activation", root.embeddedActivations, [aux + "/documents/item.png"]);
        embedded.viewMode = "list";
        same("folder-browser.view-mode", [embedded.viewMode, embedded.viewSettings.mode], ["list", "list"]);
        embedded.submitPath(aux + "/documents/item.png", "location");
      });
      step(() => embedded.errorText !== "", function () {
        same("folder-browser.reject-file-location", [embedded.browser.currentPath, root.embeddedLocationAcceptances, root.embeddedActivations], [aux + "/documents", 1, [aux + "/documents/item.png"]]);
        embedded.browser.back();
      });
      step(embeddedReady, function () {
        same("folder-browser.navigation-clears-error", [embedded.errorText, embedded.browser.currentPath], ["", base + "/folder"]);
      });
    }
    function answered() {
      return responses.length > 0;
    }
    function index(name) {
      return fileBrowser.indexOfPath(base + "/" + name);
    }

    function createRequest(method, options, appId) {
      if (request)
        request.destroy();
      gc();
      responses = [];
      request = requestFactory.createObject(root, {
                                              method: method,
                                              appId: appId === undefined ? "unit.app" : appId,
                                              options: options || {
                                                current_folder: PortalPaths.encodeBytePath(base).bytes
                                              }
                                            });
      request.finished.connect(function (response, results) {
        root.responses = root.responses.concat([
                                                 {
                                                   response: response,
                                                   results: results
                                                 }
                                               ]);
      });
    }

    function buildOverwriteTests() {
      var folder = aux + "/overwrite";
      function save(name, app) {
        createRequest("save", {
                        current_folder: PortalPaths.encodeBytePath(folder).bytes,
                        current_name: name
                      }, app || "unit.safety");
      }
      function batch(names) {
        createRequest("saveFiles", {
                        current_folder: PortalPaths.encodeBytePath(folder).bytes,
                        files: (names || ["protected.txt", "other.txt"]).map(name => PortalPaths.encodeBytePath(name).bytes)
                      }, "unit.safety");
      }
      function pending() {
        return request.pendingReplace !== "";
      }
      step(() => true, function () {
        save("appeared.txt", "unit.appearing");
      });
      step(requestReady, function () {
        root.appearingArmed = true;
        request.accept();
      });
      step(() => pending() || answered(), function () {
        report("overwrite.appears-before-return", root.appearedAfterCheck && request.pendingReplace === folder + "/appeared.txt" && responses.length === 0, {
                 pending: request.pendingReplace,
                 responses: responses
               });
        root.appearingArmed = false;
        request.cancel();
        save("protected.txt");
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        request.declineReplace();
        same("overwrite.decline-keeps-request", [request.settled, request.pendingReplace, responses], [false, "", []]);
        same("overwrite.decline-keeps-name", request.saveName, "protected.txt");
        request.accept();
      });
      step(pending, function () {
        request.saveName = "other.txt";
        same("overwrite.name-invalidates", request.pendingReplace, "");
        request.accept();
      });
      step(pending, function () {
        same("overwrite.final-target", request.pendingReplace, folder + "/other.txt");
        request.declineReplace();
        request.saveName = "new target.txt";
        request.accept();
      });
      step(answered, function () {
        same("overwrite.changed-name-result", responses[0].results.uris, [PortalPaths.pathToUri(folder + "/new target.txt").uri]);
        save("A.txt");
      });
      step(requestReady, function () {
        request.accept();
      });
      step(answered, function () {
        same("overwrite.case-sensitive", [responses[0].response, request.pendingReplace], [0, ""]);
      });
      for (let name of ["directory", "unwritable.txt", "fifo", "dangling", "directory-link"]) {
        step(() => true, function () {
          save(name);
        });
        step(requestReady, function () {
          request.accept();
        });
        step(() => !request.busy && request.errorText !== "", function () {
          report("overwrite.refuse-" + name, !request.settled && !request.pendingReplace && responses.length === 0, request.errorText);
          request.cancel();
        });
      }
      step(() => true, function () {
        save("regular-link");
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        same("overwrite.regular-link", request.pendingReplace, folder + "/regular-link");
        request.confirmReplace();
      });
      step(answered, function () {
        same("overwrite.regular-link-result", responses[0].results.uris, [PortalPaths.pathToUri(folder + "/regular-link").uri]);
        save("protected.txt");
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        same("overwrite.request-scope", responses, []);
        request.cancel();
        batch();
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        request.confirmReplace();
      });
      step(pending, function () {
        same("overwrite.batch-no-partial", [request.pendingReplace, responses], [folder + "/other.txt", []]);
        request.declineReplace();
        request.accept();
      });
      step(pending, function () {
        same("overwrite.batch-decline-clears-all", request.pendingReplace, folder + "/protected.txt");
        request.confirmReplace();
      });
      step(pending, function () {
        request.confirmReplace();
      });
      step(answered, function () {
        same("overwrite.batch-all-approved", responses[0].results.uris, ["protected.txt", "other.txt"].map(name => PortalPaths.pathToUri(folder + "/" + name).uri));
        batch();
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        request.confirmReplace();
      });
      step(pending, function () {
        request.currentFilter = ["Text", [[0, "*.txt"]]];
        request.accept();
      });
      step(pending, function () {
        same("overwrite.filter-clears-approval", request.pendingReplace, folder + "/protected.txt");
        request.cancel();
        batch();
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        request.confirmReplace();
      });
      step(pending, function () {
        request.browser.navigate(folder + "/child");
      });
      step(requestReady, function () {
        request.browser.navigate(folder);
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        same("overwrite.folder-clears-approval", request.pendingReplace, folder + "/protected.txt");
        request.cancel();
      });
      var three = ["protected.txt", "other.txt", "third.txt"], four = three.concat("late-fourth.txt");
      step(() => true, function () {
        batch(three);
      });
      step(requestReady, function () {
        request.accept();
      });
      for (let name of three) {
        step(pending, function () {
          same("overwrite.three-no-early-return", [request.pendingReplace, responses], [folder + "/" + name, []]);
          request.confirmReplace();
        });
      }
      step(answered, function () {
        same("overwrite.three-manual-result", responses[0].results.uris, three.map(name => PortalPaths.pathToUri(folder + "/" + name).uri));
        batch(three);
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        same("overwrite.apply-all-count", request.pendingReplaceCount, 3);
        report("overwrite.facts-without-listing", request.browser.indexOfPath(request.pendingReplace) === -1 && request.pendingReplaceItem.name === "protected.txt" && request.pendingReplaceItem.size === 19 && request.pendingReplaceItem.modified > 0, request.pendingReplaceItem);
        request.confirmReplace(true);
      });
      step(answered, function () {
        same("overwrite.apply-all-result", responses[0].results.uris, three.map(name => PortalPaths.pathToUri(folder + "/" + name).uri));
        batch(four);
      });
      step(requestReady, function () {
        request.accept();
      });
      step(pending, function () {
        same("overwrite.apply-all-count", request.pendingReplaceCount, 3);
        mutateFiles("import sys; open(sys.argv[1], 'w').write('APPEARED fourth\\n')", [folder + "/late-fourth.txt"]);
      });
      step(() => !mutationRunning && mutationSucceeded, function () {
        request.confirmReplace(true);
      });
      step(pending, function () {
        same("overwrite.apply-all-new-path-asked", [request.pendingReplace, request.pendingReplaceCount, responses], [folder + "/late-fourth.txt", 1, []]);
        request.declineReplace();
        request.accept();
      });
      step(pending, function () {
        same("overwrite.apply-all-Back-forgets", [request.pendingReplace, request.pendingReplaceCount, responses], [folder + "/protected.txt", 4, []]);
        request.confirmReplace(true);
      });
      step(answered, function () {
        same("overwrite.apply-all-late-result", responses[0].results.uris, four.map(name => PortalPaths.pathToUri(folder + "/" + name).uri));
      });
    }
    function buildPreviewSampleTests() {
      step(() => true, function () {
        same("preview-samples.initial", PreviewSamples.needsSample([], false), true);
        same("preview-samples.while-growing", PreviewSamples.needsSample([
                                                                           {
                                                                             state: "ready",
                                                                             growing: false
                                                                           }
                                                                         ], true), true);
        same("preview-samples.first-after-growth", PreviewSamples.needsSample([
                                                                                {
                                                                                  state: "ready",
                                                                                  growing: true
                                                                                }
                                                                              ], false), true);
        same("preview-samples.until-ready", PreviewSamples.needsSample([
                                                                         {
                                                                           state: "loading",
                                                                           growing: false
                                                                         }
                                                                       ], false), true);
        same("preview-samples.finished", PreviewSamples.needsSample([
                                                                      {
                                                                        state: "ready",
                                                                        growing: false
                                                                      }
                                                                    ], false), false);
        var target = {};
        var renderer = {
          width: 696,
          height: 447,
          mapToItem: function (item, x, y, width, height) {
            return {
              target: item === target,
              x: x + 70,
              y: y + 77,
              width: width,
              height: height
            };
          }
        };
        same("preview-samples.pixel-frame", PreviewSamples.pixelFrame(renderer, target), {
               target: true,
               x: 70,
               y: 77,
               width: 696,
               height: 447
             });
        same("preview-samples.pixel-frame-empty", PreviewSamples.pixelFrame(null, target), null);
      });
    }

    Loader {
      id: sidebarRailSample
      parent: favoriteWindow.contentItem
      active: false
      sourceComponent: FilePlacesRail {
        width: 190 * Style.uiScaleRatio
        height: 220
        title: "Places"
        titleRowHeight: 36
        browser: QtObject {
          property string currentPath: "/sidebar-favorite-0"
          signal navigationRequested
          function navigate(path) {
            currentPath = path;
          }
        }
      }
    }
    function findSidebarItem(item, predicate) {
      if (predicate(item))
        return item;
      for (var child of item.children || []) {
        var found = findSidebarItem(child, predicate);
        if (found)
          return found;
      }
      return null;
    }
    function sidebarFavoriteRows(count) {
      return Array.from({
                          length: count
                        }, (_, i) => ({
                          name: "Favorite " + i,
                          path: "/sidebar-favorite-" + i,
                          kind: "bookmark"
                        }));
    }
      function checkLandingGeometry(name, rail) {
      var state = rail.snapshot(rail), clip = state.clip;
      var rows = state.rows.filter(row => row.kind === "bookmark");
      var mark = state.marks[0];
      report(name, state.marks.length === 1 && rows.some(row => row.selected) && Number.isInteger(mark.localY) && mark.x >= clip.x && mark.y >= clip.y && mark.x + mark.width <= clip.x + clip.width && mark.y + mark.height <= clip.y + clip.height && rows.every(row => mark.y + mark.height <= row.y || mark.y >= row.y + row.height), {
      mark: mark,
      clip: clip,
      rows: rows
    });
    }
      function buildSidebarRailTests() {
      var saved, rail, favorites, scroll, volumeBefore;
      step(() => Settings.isLoaded && I18n.isLoaded && !FilePlaces.loading, function () {
      saved = {
      scale: Settings.data.general.scaleRatio,
      places: FilePlaces._places,
      favorites: FilePlaces._favorites,
      recent: FilePlaces._recentFolders,
      volumes: FileVolumes._volumes
    };
      FilePlaces._places = [];
      FilePlaces._favorites = sidebarFavoriteRows(2);
      FilePlaces._recentFolders = [];
      FileVolumes._volumes = [];
      sidebarRailSample.active = true;
    });
      for (let scale of [1, 0.8]) {
      for (let card of [false, true]) {
      step(() => sidebarRailSample.item !== null, function () {
      Settings.data.general.scaleRatio = scale;
      rail = sidebarRailSample.item;
      rail.card = card;
      FilePlaces._favorites = sidebarFavoriteRows(2);
    });
      step(() => rail.snapshot(rail).rows.length === 2, function () {
      favorites = findSidebarItem(rail, item => item instanceof FileFavorites);
      scroll = findSidebarItem(rail, item => item.contentY !== undefined && item.contentHeight !== undefined);
      scroll.contentY = 0;
      var paint = rail.children.find(item => item.color !== undefined && item.radius !== undefined);
      report("places.box-" + scale + "-" + card, paint.radius === (card ? Style.radiusM : 0) && String(paint.color) === String(card ? AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant) : Qt.rgba(0, 0, 0, 0)) && String(paint.border.color) === String(card ? Style.boxBorderColor : Qt.rgba(0, 0, 0, 0)), {
      color: String(paint.color),
      radius: paint.radius
    });
      favorites.startDrag("/sidebar-favorite-1");
      favorites._landing = {
      valid: true,
      index: 0,
      before: "/sidebar-favorite-0",
      changed: true
    };
    });
      step(() => true, function () {
      checkLandingGeometry("places.mark-first-" + scale + "-" + card, rail);
      favorites._landing = {
      valid: true,
      index: 2,
      before: null,
      changed: true
    };
    });
      step(() => true, function () {
      checkLandingGeometry("places.mark-last-" + scale + "-" + card, rail);
      favorites.cancelDrag();
      FilePlaces._favorites = sidebarFavoriteRows(18);
    });
      step(() => rail.snapshot(rail).rows.length === 18, function () {
      scroll.contentY = Math.max(0, scroll.contentHeight - scroll.height);
      favorites.startDrag("/sidebar-favorite-0");
      favorites._landing = {
      valid: true,
      index: 18,
      before: null,
      changed: true
    };
    });
      step(() => true, function () {
      checkLandingGeometry("places.mark-scrolled-last-" + scale + "-" + card, rail);
      favorites.cancelDrag();
    });
    }
    }
      step(() => true, function () {
      FilePlaces._favorites = [];
      FileVolumes._volumes = [
      {
      id: "sidebar-device",
      name: "Sidebar USB",
      path: "",
      mounted: false,
      kind: "volume"
    }
      ];
    });
      step(() => rail.snapshot(rail).rows.some(row => row.kind === "volume"), function () {
      var entry = findSidebarItem(rail, item => item instanceof NSidebarEntry && item.text === "Sidebar USB" && item.visible);
      volumeBefore = {
      row: rail.snapshot(rail).rows.find(row => row.kind === "volume"),
      y: entry.mapToItem(rail, 0, 0).y,
      font: entry.font.family,
      weight: entry.font.weight
    };
      FileVolumes._busy = "sidebar-device";
    });
      step(() => true, function () {
      var entry = findSidebarItem(rail, item => item instanceof NSidebarEntry && item.text === "Sidebar USB" && item.visible);
      var row = rail.snapshot(rail).rows.find(row => row.kind === "volume");
      report("places.mounting-entry-keeps-name-geometry", entry !== null && row.height === volumeBefore.row.height && entry.mapToItem(rail, 0, 0).y === volumeBefore.y && entry.font.family === volumeBefore.font && entry.font.weight === volumeBefore.weight, {
      before: volumeBefore,
      after: row,
      font: entry.font.family,
      weight: entry.font.weight
    });
      FileVolumes._busy = "";
    });
      step(() => true, function () {
      sidebarRailSample.active = false;
      FilePlaces._places = saved.places;
      FilePlaces._favorites = saved.favorites;
      FilePlaces._recentFolders = saved.recent;
      FileVolumes._volumes = saved.volumes;
      Settings.data.general.scaleRatio = saved.scale;
      gc();
    });
    }
      Loader {
      id: sidebarSample
      active: false
      sourceComponent: Item {
      property alias box: boxSample
      property alias entry: entrySample
      property alias reference: referenceText
      NSidebarBox {
      id: boxSample
      width: 200
      height: 200
    }
      NSidebarEntry {
      id: entrySample
      width: 180
      text: "Sidebar"
      icon: "folder"
    }
      NText {
      id: referenceText
    }
    }
    }
      function buildSidebarTests() {
      step(() => Settings.isLoaded && I18n.isLoaded, function () {
      sidebarSample.active = true;
    });
      for (let card of [false, true]) {
      step(() => sidebarSample.item !== null, function () {
      sidebarSample.item.box.card = card;
    });
      step(() => true, function () {
      var box = sidebarSample.item.box, paint = box.children.find(item => item.color !== undefined);
      report("sidebar.box-" + card, paint.radius === (card ? Style.radiusM : 0) && String(paint.color) === String(card ? AtmoColor.smartAlpha(AtmoColor.mSurfaceVariant) : Qt.rgba(0, 0, 0, 0)) && String(paint.border.color) === String(card ? Style.boxBorderColor : Qt.rgba(0, 0, 0, 0)), {
      color: String(paint.color),
      radius: paint.radius
    });
    });
    }
      for (let state of [[false, false], [false, true], [true, false], [true, true]]) {
      step(() => true, function () {
      sidebarSample.item.entry.selected = state[0];
      sidebarSample.item.entry.hovered = state[1];
    });
      step(() => {
      var entry = sidebarSample.item.entry, paint = entry.children.find(item => item.color !== undefined);
      var fill = state[0] ? AtmoColor.mPrimary : state[1] ? AtmoColor.mHover : Qt.rgba(0, 0, 0, 0);
      var foreground = state[0] ? AtmoColor.mOnPrimary : state[1] ? AtmoColor.mOnHover : AtmoColor.mOnSurface;
      return String(paint.color) === String(fill) && String(entry.foreground) === String(foreground);
    }, function () {
      var entry = sidebarSample.item.entry, paint = entry.children.find(item => item.color !== undefined);
      var fill = state[0] ? AtmoColor.mPrimary : state[1] ? AtmoColor.mHover : Qt.rgba(0, 0, 0, 0);
      var foreground = state[0] ? AtmoColor.mOnPrimary : state[1] ? AtmoColor.mOnHover : AtmoColor.mOnSurface;
      same("sidebar.entry-" + state.join("-"), [entry.filled, String(paint.color), String(entry.foreground), entry.font.family, entry.font.weight, entry.inset], [state[0] || state[1], String(fill), String(foreground), sidebarSample.item.reference.font.family, Style.fontWeightSemiBold, Style.marginS]);
    });
    }
      step(() => true, function () {
      var entry = sidebarSample.item.entry;
      // This isolated fixture does not register the installed icon set.
      var descriptor = {
      type: "font",
      char: "F",
      fontFamily: sidebarSample.item.reference.font.family
    };
      entry.icon = descriptor;
      var icon = entry.children.find(item => item.spacing !== undefined).children.find(item => item instanceof AtmoIcon);
      same("sidebar.entry-icon-descriptor", icon.icon, descriptor);
      sidebarSample.active = false;
      gc();
    });
    }
      function buildTests() {
      buildSidebarTests();
      buildSidebarRailTests();
      buildTooltipGateTests();
      buildScrollWorkTests();
      buildPreviewSampleTests();
      buildLookReviewTests();
      same("listing.readiness", [listingReady(null), listingReady({
      status: "loading",
      listingSettled: false
    }), listingReady({
      status: "ready",
      listingSettled: false
    }), listingReady({
      status: "ready",
      listingSettled: true
    }), listingReady({
      status: "error",
      listingSettled: true
    })], [false, false, false, true, false]);
      OverlayCases.build(root);
      buildPopupTests();
      QuestionCases.build(root);
      buildQuestionTests();
      PreviewLayoutCases.build(root);
      EmptyMenuCases.build(root);
      buildPreviewFrameTests();
      BarLayoutCases.build(root);
      buildBarTests();
      buildScrollGeometryTests();
      buildSmallBarTests();
      buildFavoriteTests();
      PlaceCases.build(root, PortalPaths, FilePlaces);
      step(() => true, function () {
      same("playback.initial", [playback.status, playback.playing, playback.seekable], ["idle", false, false]);
      playback.toggle();
      playback.seek(10000);
      same("playback.inactive-intents", [playback.playing, playback.position], [false, 0]);
      playback.setVolume(-1);
      same("playback.volume-low", playback.volume, 0);
      playback.setVolume(3);
      same("playback.volume-high", playback.volume, 1);
      playback.setVolume(0.5);
      playback.volumeBy(-0.05);
      report("playback.volume-step", Math.abs(playback.volume - 0.45) < 0.00001, playback.volume);
      playback.setVolume(NaN);
      report("playback.invalid-volume", Math.abs(playback.volume - 0.45) < 0.00001, playback.volume);
      same("playback.times", [playback.time(-1000), playback.time(65000), playback.time(3661000)], ["0:00", "1:05", "1:01:01"]);
      var measure = text => Array.from(text).length;
      same("labels.extension-attached", FileLabels.lines("Weekend itinerary.pdf", 14, measure), ["Weekend", "itinerary.pdf"]);
      same("labels.dots", FileLabels.lines("release.v1 notes.md", 12, measure), ["release.v1", "notes.md"]);
      same("labels.long-word", FileLabels.lines("Supercalifragilistic.txt", 8, measure), ["Supercalifragilistic.txt"]);
      same("labels.cjk", FileLabels.lines("週末旅行計画書.pdf", 5, measure), ["週末旅行計画書.pdf"]);
      same("labels.extension-only", FileLabels.lines(".extension", 5, measure), [".extension"]);
      same("labels.two-lines-only", FileLabels.lines("one two three four.txt", 7, measure), ["one two", "three four.txt"]);
      same("breadcrumbs.home", fileBrowser.breadcrumbParts("/home/tester/Documents", "/home/tester"), ["Home", "Documents"]);
      same("breadcrumbs.outside", fileBrowser.breadcrumbParts("/var/log", "/home/tester"), ["var", "log"]);
      same("breadcrumbs.component-boundary", fileBrowser.breadcrumbParts("/home/tester2/Documents", "/home/tester"), ["home", "tester2", "Documents"]);
    });
      step(() => true, function () {
      playback.source = PortalPaths.pathToUri(aux + "/previews/unit.wav").uri;
      playback.active = true;
    });
      // PlayingState precedes asynchronous output initialization. Observe the
      // actual clock before exercising pause/seek against that initialized output.
      step(() => playback.status === "ready" && playback.playing && playback.duration > 0 && playback.position > 0, function () {
      report("playback.clock-running", playback.position > 0, playback.position);
      report("playback.autoplay", playback.seekable && playback.duration === 8000, playback.snapshot);
      playback.toggle();
      playback.seek(-1000);
    });
      step(() => !playback.playing && playback.position === 0, function () {
      same("playback.seek-low", playback.position, 0);
      playback.seek(playback.duration + 1000);
    });
      step(() => playback.position === playback.duration, function () {
      same("playback.seek-high", playback.position, 8000);
      playback.active = false;
    });
      step(() => playback.status === "idle" && !playback.playing && playback.position === 0, function () {
      same("playback.close-stops", playback.status, "idle");
      same("playback.close-destroys-engine", playback.snapshot.engineActive, false);
    });
      step(() => !FilePlaces.loading && Object.keys(FilePlaces.xdgFolders).length > 0, function () {
      IconCases.run(FileTypes, FilePlaces, AtmoColor, JSON.parse(Quickshell.env("FILECHOOSER_ICON_SCHEMES")), report, same);
    });
      step(() => FileChooserMemory.ready && I18n.isLoaded, function () {
      createRequest("open", undefined, "dev.filechooser.Fieldwork");
    });
      step(() => requestReady() && request.appEntry !== null, function () {
      same("request.app-entry", [request.appName, request.appIcon, request.appOptionsLabel], ["Fieldwork", Quickshell.env("XDG_DATA_HOME") + "/applications/fieldwork.svg", "Options from Fieldwork"]);
      request.cancel();
      createRequest("open", undefined, "");
    });
      step(requestReady, function () {
      same("request.app-empty", [request.appName, request.appIcon, request.appOptionsLabel], ["", "", "Options from the app"]);
      request.cancel();
      createRequest("open", undefined, "dev.filechooser.Unknown");
    });
      step(requestReady, function () {
      same("request.app-unknown", [request.appName, request.appIcon, request.appOptionsLabel], ["", "", "Options from the app"]);
      request.cancel();
    });
      step(() => I18n.isLoaded && preview.pdfDetectionDone, function () {
      same("preview.idle", preview.status, "idle");
      report("preview.pdf-detection", typeof preview.pdfAvailable === "boolean", preview.pdfAvailable);
      preview.item = {
      path: aux + "/previews/small.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.small", [preview.kind, preview.status, preview.text, preview.truncated], ["text", "ready", "Hello, 世界\n", false]);
      preview.item = {
      path: aux + "/previews/large.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.large", [preview.text.length, preview.truncated, preview.status], [262144, true, "ready"]);
      preview.item = {
      path: aux + "/previews/limit.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.exact-limit", [preview.text.length, preview.truncated, preview.status], [262144, false, "ready"]);
      preview.item = {
      path: aux + "/previews/cut.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.multibyte-cut", [preview.text.length, preview.truncated, preview.status, preview.text.endsWith("c")], [262143, true, "ready", true]);
      preview.item = {
      path: aux + "/previews/invalid.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.invalid-utf8", [preview.status, preview.text, preview.errorText], ["error", "", I18n.tr("widgets.file-picker.preview-unavailable")]);
      preview.item = {
      path: aux + "/previews/nul.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.binary-nul", preview.status, "error");
      preview.item = {
      path: aux + "/previews/invalid-cut.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.invalid-before-cut", preview.status, "error");
      preview.item = {
      path: aux + "/previews/missing.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.missing", [preview.status, preview.text], ["error", ""]);
      preview.item = {
      path: aux + "/previews/unreadable.txt"
    };
    });
      step(() => preview.status !== "loading", function () {
      same("preview.unreadable", preview.status, "error");
      preview.item = {
      path: aux + "/previews/stale.txt"
    };
      staleStarted = Date.now();
    });
      step(() => Date.now() - staleStarted > 200, function () {
      preview.item = {
      path: aux + "/image.png"
    };
      same("preview.kind-switch", [preview.kind, preview.status, preview.text, preview.truncated], ["image", "ready", "", false]);
      mutate.command = ["timeout", "3", "python3", "-c", "import sys; open(sys.argv[1], 'w').write('outdated')", aux + "/previews/stale.txt"];
      mutate.running = true;
      staleStarted = Date.now();
    });
      step(() => !mutate.running && Date.now() - staleStarted > 300, function () {
      same("preview.stale-reply", [preview.kind, preview.status, preview.text], ["image", "ready", ""]);
      preview.item = null;
      same("preview.clear", [preview.status, preview.text, preview.path], ["idle", "", ""]);
    });
      step(() => FileChooserMemory.ready && I18n.isLoaded, function () {
      for (var name of ["With space", "hash#name", "percent%20literal", "question?mark", "résumé", "a b/c d"]) {
      var path = aux + "/escaped/" + name;
      same("paths.helper." + name, PortalPaths.qmlUrlToPath(Qt.url(PortalPaths.pathToUri(path).uri).toString()), {
      ok: true,
      path: path
    });
    }
      same("paths.helper.strict-portal-spaces", PortalPaths.uriToPath("file:///With space").ok, false);
      same("paths.helper.invalid-urls", ["file:///bad%ZZ", "file://remote/folder", "file:///hash#name", "file:///question?mark"].map(url => PortalPaths.qmlUrlToPath(url).ok), [false, false, false, false]);
      same("types.bytes-zero", FileTypes.formatSize(0), "0 B");
      same("types.bytes-small", [3, 40, 648, 1023].map(bytes => FileTypes.formatSize(bytes)), ["3 B", "40 B", "648 B", "1023 B"]);
      same("types.size-scaled", [1024, 1536, 1048576].map(bytes => FileTypes.formatSize(bytes)), ["1.0 KiB", "1.5 KiB", "1.0 MiB"]);
      same("types.size-german", FileTypes.formatSize(1536, Qt.locale("de_DE")), "1,5 KiB");
      var date = new Date(2026, 9, 18, 2, 0, 0);
      same("types.date-us", FileTypes.formatDate(date, Qt.locale("en_US")), "10/18/26 2:00\u202fAM");
      same("types.date-british", FileTypes.formatDate(date, Qt.locale("en_GB")), "18/10/2026 02:00");
      same("types.date-german", FileTypes.formatDate(date, Qt.locale("de_DE")), "18.10.26 02:00");
      same("types.date-system", FileTypes.formatDate(date), date.toLocaleString(Qt.locale(), Locale.ShortFormat));
      same("memory.initial-home", FileChooserMemory.folderFor("unknown"), FileChooserMemory.home);
      same("memory.initial-recent", FileChooserMemory.recentLocations, []);
      same("types.webp", FileTypes.previewKind("photo.webp"), "animatedImage");
      same("types.image", FileTypes.previewKind("photo.png"), "image");
      same("types.media", [FileTypes.previewKind("clip.mp4"), FileTypes.previewKind("song.flac"), FileTypes.previewKind("doc.pdf"), FileTypes.previewKind("main.qml"), FileTypes.previewKind("blob.bin")], ["video", "audio", "pdf", "text", "none"]);
      report("types.glob-brackets", FileTypes.matchesGlob("photo1.png", "photo[0-9].png", true), "photo1.png");
      fileBrowser.navigate(base);
    });
      step(ready, function () {
      same("browser.navigate", fileBrowser.currentPath, base);
      same("browser.natural-name", names(), ["empty", "folder", "Alpha.txt", "item2.txt", "item10.png"]);
      report("browser.has-hidden", fileBrowser.hasHidden, fileBrowser.hasHidden);
      beforeNames = names();
      fileBrowser.navigate(base + "/missing");
    });
      step(() => fileBrowser.status === "error" && fileBrowser.listingSettled, function () {
      same("browser.failure-keeps-folder", fileBrowser.currentPath, base);
      same("browser.failure-keeps-listing", names(), beforeNames);
      report("browser.failure-inline", fileBrowser.errorText.length > 0, fileBrowser.errorText);
      same("browser.missing-copy", fileBrowser.errorText, "Can't open missing: the folder doesn't exist. Choose another folder.");
      fileBrowser.navigate(aux + "/no-search");
    });
      step(() => fileBrowser.status !== "loading", function () {
      same("browser.search-permission-keeps-folder", fileBrowser.currentPath, base);
      same("browser.search-permission-copy", fileBrowser.errorText, "Can't open no-search: you don't have permission. Choose another folder.");
      fileBrowser.navigate(base + "/Alpha.txt");
    });
      step(() => fileBrowser.status === "error", function () {
      same("browser.not-folder-copy", fileBrowser.errorText, "Can't open Alpha.txt: it isn't a folder. Choose another folder.");
      fileBrowser.navigate(base + "/folder");
    });
      step(ready, function () {
      same("browser.empty", names(), []);
      fileBrowser.back();
    });
      step(ready, function () {
      same("browser.back", fileBrowser.currentPath, base);
      fileBrowser.forward();
    });
      step(ready, function () {
      same("browser.forward", fileBrowser.currentPath, base + "/folder");
      fileBrowser.up();
    });
      step(ready, function () {
      same("browser.up", fileBrowser.currentPath, base);
      fileBrowser.sortDescending = true;
    });
      step(ready, function () {
      same("browser.descending-folders-first", names(), ["folder", "empty", "item10.png", "item2.txt", "Alpha.txt"]);
      fileBrowser.sortDescending = false;
      fileBrowser.sortKey = "size";
    });
      step(ready, function () {
      same("browser.size", names().slice(2), ["item10.png", "Alpha.txt", "item2.txt"]);
      fileBrowser.sortDescending = true;
    });
      step(ready, function () {
      same("browser.size-descending", names().slice(2), ["item2.txt", "Alpha.txt", "item10.png"]);
      fileBrowser.sortDescending = false;
      fileBrowser.sortKey = "type";
    });
      step(ready, function () {
      same("browser.type", names().slice(2), ["item10.png", "Alpha.txt", "item2.txt"]);
      fileBrowser.sortDescending = true;
    });
      step(ready, function () {
      same("browser.type-descending", names().slice(2), ["item2.txt", "Alpha.txt", "item10.png"]);
      fileBrowser.sortDescending = false;
      fileBrowser.sortKey = "modified";
    });
      step(ready, function () {
      same("browser.modified", names().slice(2), ["item2.txt", "Alpha.txt", "item10.png"]);
      fileBrowser.sortDescending = true;
    });
      step(ready, function () {
      same("browser.modified-descending", names().slice(2), ["item10.png", "Alpha.txt", "item2.txt"]);
      fileBrowser.sortKey = "name";
      fileBrowser.sortDescending = false;
      fileBrowser.showHidden = true;
    });
      step(ready, function () {
      report("browser.show-hidden", names().includes(".hidden.txt"), names());
      fileBrowser.showHidden = false;
      fileBrowser.nameFilter = ["Text", [[0, "*.txt"]]];
    });
      step(ready, function () {
      same("browser.glob-filter-keeps-folders", names(), ["empty", "folder", "Alpha.txt", "item2.txt"]);
      fileBrowser.nameFilter = ["Images", [[1, "image/png"]]];
    });
      step(() => ready() && FileTypes.matchesFilter("item10.png", ["Images", [[1, "image/png"]]]), function () {
      same("browser.mime-filter", names(), ["empty", "folder", "item10.png"]);
      report("types.mime-subclass", FileTypes.matchesFilter("main.py", ["Text", [[1, "text/plain"]]]), "main.py");
      report("types.mime-wildcard", FileTypes.matchesFilter("photo.webp", ["Images", [[1, "image/*"]]]), "photo.webp");
      fileBrowser.nameFilter = null;
    });
      step(ready, function () {
      selection.click(index("folder"), Qt.NoModifier);
      same("selection.file-kind", selection.selectedPaths, []);
      same("selection.folder-cursor", selection.cursor, index("folder"));
      selection.click(index("Alpha.txt"), Qt.NoModifier);
      same("selection.single", selection.selectedPaths, [base + "/Alpha.txt"]);
      selection.multiple = true;
      selection.click(index("item10.png"), Qt.ShiftModifier);
      same("selection.range", selection.selectedPaths, [base + "/Alpha.txt", base + "/item2.txt", base + "/item10.png"]);
      selection.click(index("item2.txt"), Qt.ControlModifier);
      same("selection.toggle", selection.selectedPaths, [base + "/Alpha.txt", base + "/item10.png"]);
      selection.clear();
      selection.move(1, false);
      same("selection.move-to-first", selection.cursor, 0);
      selection.click(index("Alpha.txt"), Qt.NoModifier);
      selection.move(1, true);
      same("selection.shift-move", selection.selectedPaths, [base + "/Alpha.txt", base + "/item2.txt"]);
      selection.clear();
      selection.typeAhead("a");
      same("selection.type-ahead", selection.selectedPaths, [base + "/Alpha.txt"]);
      selection.selectAll();
      same("selection.all-files", selection.selectedPaths.length, 3);
      selection.multiple = false;
      same("selection.single-revalidation", selection.selectedPaths.length, 1);
      selection.selectable = "folders";
      same("selection.kind-revalidation", selection.selectedPaths, []);
      selection.multiple = true;
      selection.selectAll();
      same("selection.all-folders", selection.selectedPaths, [base + "/empty", base + "/folder"]);
      selection.selectable = "files";
      selection.click(index("item10.png"), Qt.NoModifier);
      fileBrowser.nameFilter = ["Text", [[0, "*.txt"]]];
    });
      step(ready, function () {
      same("selection.filter-revalidation", selection.selectedPaths, []);
      fileBrowser.nameFilter = null;
      selection.click(index("Alpha.txt"), Qt.NoModifier);
      fileBrowser.sortDescending = true;
    });
      step(ready, function () {
      same("selection.sort-preserves-path", selection.selectedPaths, [base + "/Alpha.txt"]);
      same("selection.sort-remaps-cursor", fileBrowser.entry(selection.cursor).path, base + "/Alpha.txt");
      fileBrowser.refresh();
    });
      step(ready, function () {
      same("selection.refresh-preserves-path", selection.selectedPaths, [base + "/Alpha.txt"]);
      fileBrowser.navigate(base + "/folder");
    });
      step(ready, function () {
      same("selection.navigation-clears", selection.selectedPaths, []);
      fileBrowser.navigate(base);
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      current_name: "draft.txt",
      accept_label: "Upload"
    });
    });
      step(requestReady, function () {
      same("request.accept-label", request.acceptLabel, "Upload");
      same("request.prefilled-name", request.saveName, "draft.txt");
      same("request.no-memory-before-accept", FileChooserMemory.recentLocations, []);
      memoryView.reload();
      memoryView.waitForJob();
      same("request.no-disk-before-accept", memoryView.loaded, false);
      request.cancel();
      request.accept();
      request.cancel();
      same("request.cancel-once", responses.map(r => r.response), [1]);
      same("request.cancel-no-memory", FileChooserMemory.recentLocations, []);
      createRequest("open", {
      current_folder: [47, 0, 47]
    });
    });
      step(answered, function () {
      same("request.bad-path-settles-failed", responses.map(r => r.response), [2]);
      request.cancel();
      request.fail("service lost");
      same("request.failed-once", responses.length, 1);
      createRequest("open", {
      current_file: PortalPaths.encodeBytePath(base + "/Alpha.txt").bytes,
      choices: [["quality", "Quality", [["low", "Low"], ["high", "High"]], "low"], ["enabled", "Enabled", [], "true"], ["fallback", "Fallback", [["first", "First"], ["next", "Next"]], ""], ["unchecked", "Unchecked", [], ""]],
      filters: [["Text", [[0, "*.txt"]]]],
      current_filter: ["Text", [[0, "*.txt"]]]
    });
    });
      step(requestReady, function () {
      same("request.current-file-folder", request.browser.currentPath, base);
      same("request.preselection", request.selection.selectedPaths, [base + "/Alpha.txt"]);
      same("request.choices-order", request.choices.map(choice => choice[0]), ["quality", "enabled", "fallback", "unchecked"]);
      same("request.choices-defaults", request.choiceValues, {
      quality: "low",
      enabled: "true",
      fallback: "first",
      unchecked: "false"
    });
      request.setChoice("quality", "high");
      request.setChoice("enabled", "false");
      request.accept();
      request.accept();
    });
      step(answered, function () {
      same("request.open-success", responses[0].response, 0);
      same("request.open-uri", responses[0].results.uris, [PortalPaths.pathToUri(base + "/Alpha.txt").uri]);
      same("request.choices", responses[0].results.choices, [["quality", "high"], ["enabled", "false"], ["fallback", "first"], ["unchecked", "false"]]);
      same("request.current-filter", responses[0].results.current_filter, ["Text", [[0, "*.txt"]]]);
      same("request.writable", responses[0].results.writable, true);
      request.cancel();
      request.accept();
      same("request.success-once", responses.length, 1);
      same("memory.success-recorded", FileChooserMemory.folderFor("unit.app"), base);
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      current_name: "item2.txt"
    });
    });
      step(requestReady, function () {
      request.accept();
    });
      step(() => request.pendingReplace !== "", function () {
      same("request.replace-path", request.pendingReplace, base + "/item2.txt");
      same("request.replace-not-settled", responses, []);
      request.saveName = "new # résumé.txt";
      same("request.edit-invalidates-replace", request.pendingReplace, "");
      request.accept();
    });
      step(answered, function () {
      same("request.save-byte-safe", responses[0].results.uris, [PortalPaths.pathToUri(base + "/new # résumé.txt").uri]);
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      current_name: "item2.txt"
    });
    });
      step(requestReady, function () {
      request.accept();
    });
      step(() => request.pendingReplace !== "", function () {
      request.browser.navigate(base + "/folder");
      same("request.navigation-invalidates-replace", request.pendingReplace, "");
      request.confirmReplace();
    });
      step(requestReady, function () {
      same("request.navigation-no-stale-result", responses, []);
      request.browser.navigate(base);
    });
      step(requestReady, function () {
      request.accept();
    });
      step(() => request.pendingReplace !== "", function () {
      request.confirmReplace();
    });
      step(answered, function () {
      same("request.replace-confirmed", responses[0].response, 0);
      createRequest("saveFiles", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      files: [PortalPaths.encodeBytePath("item10.png").bytes, PortalPaths.encodeBytePath("brand-new.txt").bytes, PortalPaths.encodeBytePath("item2.txt").bytes]
    });
    });
      step(requestReady, function () {
      request.accept();
    });
      step(() => request.pendingReplace !== "", function () {
      same("request.saveFiles-first-replace", request.pendingReplace, base + "/item10.png");
      request.confirmReplace();
    });
      step(() => request.pendingReplace !== "", function () {
      same("request.saveFiles-second-replace", request.pendingReplace, base + "/item2.txt");
      same("request.saveFiles-not-partial", responses, []);
      request.confirmReplace();
    });
      step(answered, function () {
      same("request.saveFiles-order", responses[0].results.uris, ["item10.png", "brand-new.txt", "item2.txt"].map(name => PortalPaths.pathToUri(base + "/" + name).uri));
      createRequest("saveFiles", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      files: [PortalPaths.encodeBytePath("child.txt").bytes]
    });
    });
      step(requestReady, function () {
      request.selection.click(request.browser.indexOfPath(base + "/folder"), Qt.NoModifier);
      request.accept();
    });
      step(answered, function () {
      same("request.saveFiles-selected-folder", responses[0].results.uris, [PortalPaths.pathToUri(base + "/folder/child.txt").uri]);
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(base).bytes
    });
    });
      step(requestReady, function () {
      for (var name of ["", ".", "..", "bad\u0000name"]) {
      request.saveName = name;
      request.accept();
      report("request.invalid-name-" + JSON.stringify(name), request.errorText !== "" && !request.settled, request.errorText);
    }
      request.saveName = "stale.txt";
      request.accept();
      request.cancel();
    });
      step(() => !request.busy, function () {
      same("request.cancel-inflight", responses.map(r => r.response), [1]);
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      directory: true
    });
    });
      step(requestReady, function () {
      request.accept();
    });
      step(answered, function () {
      same("request.open-current-directory", responses[0].results.uris, [PortalPaths.pathToUri(base).uri]);
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      multiple: true
    });
    });
      step(requestReady, function () {
      request.selection.selectAll();
      request.accept();
    });
      step(answered, function () {
      same("request.multiple-open", responses[0].results.uris.length, 3);
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(aux + "/vanish").bytes
    });
    });
      step(requestReady, function () {
      request.selection.click(0, Qt.NoModifier);
      mutate.command = ["timeout", "5", "rm", aux + "/vanish/selected.txt"];
      mutate.running = true;
    });
      step(() => !mutate.running && request.selection.selectedPaths.length === 0, function () {
      same("selection.removed-file-revalidated", request.selection.selectedPaths, []);
      request.accept();
      report("request.removed-file-not-accepted", request.errorText !== "" && !request.settled, request.errorText);
      request.fail("service lost");
      request.cancel();
      same("request.service-loss-once", responses.map(r => r.response), [2]);
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(aux + "/unreadable").bytes
    });
    });
      step(requestReady, function () {
      request.selection.click(0, Qt.NoModifier);
      request.accept();
    });
      step(() => !request.busy && request.errorText !== "", function () {
      report("request.unreadable-file-inline", !request.settled && responses.length === 0, request.errorText);
      request.cancel();
    });
      buildOverwriteTests();
      step(() => true, function () {
      fileBrowser.navigate(aux + "/denied");
    });
      step(() => fileBrowser.status === "error", function () {
      same("browser.permission-keeps-folder", fileBrowser.currentPath, base);
      same("browser.permission-copy", fileBrowser.errorText, "Can't open denied: you don't have permission. Choose another folder.");
      fileBrowser.navigate(base);
    });
      step(ready, function () {
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(base).bytes
    });
    });
      step(requestReady, function () {
      var currentPreferences = [request.browser.sortKey, request.browser.sortDescending, request.browser.showHidden, request.viewMode];
      FileChooserMemory.remember("app.a", aux + "/memory0", {
      view: "list",
      sortKey: "size",
      sortDescending: true,
      showHidden: true
    });
      same("request.preferences-isolated", [request.browser.sortKey, request.browser.sortDescending, request.browser.showHidden, request.viewMode], currentPreferences);
      request.cancel();
      FileChooserMemory.remember("app.b", aux + "/memory1");
      same("memory.per-app-a", FileChooserMemory.folderFor("app.a"), aux + "/memory0");
      same("memory.per-app-b", FileChooserMemory.folderFor("app.b"), aux + "/memory1");
      same("memory.shared-fallback", FileChooserMemory.folderFor(""), aux + "/memory1");
      same("memory.unknown-fallback", FileChooserMemory.folderFor("missing.app"), aux + "/memory1");
      for (var i = 2; i < 12; i++)
      FileChooserMemory.remember("app." + i, aux + "/memory" + i);
      FileChooserMemory.remember("", aux + "/memory10");
      same("memory.top-ten", FileChooserMemory.recentLocations.length, 10);
      same("memory.newest-first-dedupe", FileChooserMemory.recentLocations, [10, 11, 9, 8, 7, 6, 5, 4, 3, 2].map(i => aux + "/memory" + i));
      mutate.command = ["timeout", "5", "rmdir", aux + "/memory9"];
      mutate.running = true;
    });
      step(() => !mutate.running, function () {
      FileChooserMemory.refresh();
    });
      step(() => !FileChooserMemory.recentLocations.includes(aux + "/memory9"), function () {
      report("memory.missing-hidden", !FileChooserMemory.recentLocations.includes(aux + "/memory9"), FileChooserMemory.recentLocations);
      createRequest("open", {}, "app.a");
    });
      step(requestReady, function () {
      same("request.remembered-folder-drives-listing", [request.browser.currentPath, request.browser.count], [aux + "/memory0", 0]);
      request.cancel();
      mutate.command = ["timeout", "5", "rmdir", aux + "/memory1"];
      mutate.running = true;
    });
      step(() => !mutate.running, function () {
      createRequest("open", {}, "app.b");
    });
      step(() => request.browser.status !== "loading", function () {
      same("request.missing-app-folder-fallback", [request.browser.currentPath, request.browser.status], [aux + "/memory10", "ready"]);
      request.cancel();
      fileBrowser.navigate(aux + "/removed");
    });
      step(ready, function () {
      mutate.command = ["timeout", "5", "rmdir", aux + "/removed"];
      mutate.running = true;
    });
      step(() => fileBrowser.currentPath === aux && ready(), function () {
      same("browser.removed-parent-fallback", fileBrowser.currentPath, aux);
      FilePlaces.refresh();
    });
      step(() => !FilePlaces.loading && FilePlaces.places.length > 1, function () {
      report("places.xdg-user-dir", FilePlaces.places.some(p => p.path === aux + "/documents"), FilePlaces.places);
      report("places.bookmark", FilePlaces.places.some(p => p.path === aux + "/bookmark" && p.name === "Test bookmark"), FilePlaces.places);
      report("places.recent-xbel", FilePlaces.recentFiles.some(p => p.path === base + "/Alpha.txt"), FilePlaces.recentFiles);
      memoryView.reload();
      memoryView.waitForJob();
    });
      step(() => memoryView.loaded, function () {
      var state = JSON.parse(memoryView.text());
      same("memory.persisted-app", state.appFolders["app.a"], aux + "/memory0");
      same("memory.persisted-preferences", state.preferences, {
      view: "list",
      sortKey: "size",
      sortDescending: true,
      showHidden: true
    });
    });
      for (let name of ["With space", "hash#name", "percent%20literal", "question?mark", "résumé", "a b/c d"]) {
      let folder = aux + "/escaped/" + name;
      let prefix = "paths." + name + ".";
      step(() => true, function () {
      fileBrowser.navigate(folder);
      staleStarted = Date.now();
    });
      step(() => ready() || Date.now() - staleStarted > 1500, function () {
      same(prefix + "ready", [fileBrowser.currentPath, fileBrowser.status], [folder, "ready"]);
      same(prefix + "listing", names(), ["fixture.txt"]);
      var segments = breadcrumbHeader.item.breadcrumbItems.filter(item => item.kind === "segment").map(item => item.text);
      same(prefix + "breadcrumbs", segments.slice(-name.split("/").length), name.split("/"));
      createRequest("open", {
      current_file: PortalPaths.encodeBytePath(folder + "/fixture.txt").bytes
    });
      staleStarted = Date.now();
    });
      step(() => requestReady() || Date.now() - staleStarted > 1500, function () {
      same(prefix + "request-ready", [request.browser.currentPath, request.browser.status, request.selection.selectedPaths], [folder, "ready", [folder + "/fixture.txt"]]);
      if (requestReady())
      request.accept();
      else
      request.cancel();
    });
      step(answered, function () {
      var uris = responses[0].results.uris || [];
      var expected = "file://" + (folder + "/fixture.txt").split("/").map(encodeURIComponent).join("/");
      same(prefix + "request-result", [responses[0].response, uris, uris.map(uri => PortalPaths.uriToPath(uri).path)], [0, [expected], [folder + "/fixture.txt"]]);
    });
    }
      step(() => true, function () {
      fileBrowser.navigate(base);
    });
      step(ready, function () {
      fileBrowser.nameFilter = null;
      fileBrowser.showHidden = false;
      root.browserQuery = "ALP";
    });
      step(() => ready() && fileBrowser.count === 1, function () {
      same("filter.substring-case", names(), ["Alpha.txt"]);
      fileBrowser.nameFilter = ["PNG", [[0, "*.png"]]];
    });
      step(() => ready() && fileBrowser.count === 0, function () {
      same("filter.type-intersection", names(), []);
      fileBrowser.nameFilter = null;
      root.browserQuery = "FOLD";
    });
      step(() => ready() && fileBrowser.count === 1, function () {
      same("filter.folders", names(), ["folder"]);
      root.browserQuery = "hidden";
    });
      step(() => ready() && fileBrowser.count === 0, function () {
      same("filter.hidden-respected", names(), []);
      fileBrowser.showHidden = true;
    });
      step(() => ready() && fileBrowser.count === 1, function () {
      same("filter.hidden-opt-in", names(), [".hidden.txt"]);
      root.browserQuery = "item";
      fileBrowser.saveFilterText = "10";
    });
      step(() => ready() && fileBrowser.count === 1, function () {
      same("filter.combined-substrings", names(), ["item10.png"]);
      fileBrowser.saveFilterText = "";
      fileBrowser.navigate(aux + "/documents");
    });
      step(ready, function () {
      same("filter.browser-navigation-keeps-input", fileBrowser.filterText, "item");
      same("filter.browser-navigation-applies-input", names(), ["item.png"]);
      root.browserQuery = "";
      createRequest("open");
    });
      step(requestReady, function () {
      request.filterText = "item";
      request.browser.navigate(aux + "/documents");
    });
      step(requestReady, function () {
      const fileBrowser = root.request.browser;
      same("filter.navigation-clears", fileBrowser.filterText, "");
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(base).bytes,
      current_name: "prefilled.md"
    });
    });
      step(requestReady, function () {
      same("filter.save-prefill", request.browser.saveFilterText, "");
      request.selection.click(request.browser.indexOfPath(base + "/Alpha.txt"), Qt.NoModifier);
      request.editSaveName("A draft.txt");
    });
      step(() => requestReady() && request.browser.count === 0, function () {
      request.browser.listingChanged();
      same("filter.save-name-revalidation", [request.saveName, request.browser.saveFilterText], ["A draft.txt", "A draft"]);
      request.saveFilterEnabled = false;
      request.editSaveName("Another draft.txt");
    });
      step(() => requestReady() && request.browser.indexOfPath(base + "/Alpha.txt") >= 0, function () {
      same("filter.save-toggle", [request.saveName, request.browser.saveFilterText], ["Another draft.txt", ""]);
      request.cancel();
      fileBrowser.navigate(aux + "/creation");
    });
      step(ready, function () {
      fileBrowser.showHidden = false;
      for (var i = 0, invalid = ["", ".", "..", "child/name", "bad\u0000name"]; i < invalid.length; i++) {
      fileBrowser.createFolder(invalid[i]);
      report("create.invalid-" + i, fileBrowser.creatingFolder && fileBrowser.createFolderError !== "", fileBrowser.createFolderError);
      fileBrowser.cancelCreateFolder();
    }
      fileBrowser.createFolder("Created");
    });
      step(() => ready() && !fileBrowser.creatingFolder, function () {
      report("create.success-model", fileBrowser.indexOfPath(aux + "/creation/Created") >= 0, names());
      fileBrowser.createFolder("Taken");
    });
      step(() => !fileBrowser.createFolderBusy && fileBrowser.createFolderError !== "", function () {
      same("create.exists-directory", fileBrowser.createFolderError, I18n.tr("widgets.file-picker.create-folder-exists"));
      report("create.error-completes-at-ready", fileBrowser.status === "ready" && !fileBrowser.operations.busy, {
      status: fileBrowser.status,
      busy: fileBrowser.operations.busy
    });
      fileBrowser.createFolder("Existing.txt");
    });
      step(() => !fileBrowser.createFolderBusy && fileBrowser.createFolderError !== "", function () {
      same("create.exists-file", fileBrowser.createFolderError, I18n.tr("widgets.file-picker.create-folder-exists"));
      fileBrowser.navigate(aux + "/write-denied");
    });
      step(ready, function () {
      fileBrowser.createFolder("Denied");
    });
      step(() => !fileBrowser.createFolderBusy && fileBrowser.createFolderError !== "", function () {
      same("create.permission", fileBrowser.createFolderError, I18n.tr("widgets.file-picker.create-folder-permission"));
      fileBrowser.navigate(aux + "/readonly");
    });
      step(ready, function () {
      fileBrowser.createFolder("Read only");
    });
      step(() => !fileBrowser.createFolderBusy && fileBrowser.createFolderError !== "", function () {
      same("create.readonly", fileBrowser.createFolderError, I18n.tr("widgets.file-picker.create-folder-readonly"));
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(aux + "/creation").bytes,
      directory: true
    });
    });
      step(requestReady, function () {
      request.beginCreateFolder();
      request.browser.createFolder("Folder selection");
    });
      step(() => requestReady() && !request.browser.creatingFolder, function () {
      same("create.folder-selection", request.selection.selectedPaths, [aux + "/creation/Folder selection"]);
      request.cancel();
      createRequest("save", {
      current_folder: PortalPaths.encodeBytePath(aux + "/creation").bytes,
      current_name: "draft.txt"
    });
    });
      step(requestReady, function () {
      request.beginCreateFolder();
      request.browser.createFolder("Save folder");
    });
      step(() => requestReady() && !request.browser.creatingFolder, function () {
      same("create.save-stays-in-folder", [request.browser.currentPath, request.saveName, request.selection.cursor >= 0], [aux + "/creation", "draft.txt", true]);
      request.cancel();
      tooltipOwner = tooltipOwnerFactory.createObject(root);
      TooltipService.show(tooltipOwner, "Folder action", "auto", 5000);
      tooltipOwner.destroy();
      gc();
      tooltipOwner = null;
    });
      step(() => !TooltipService.pendingTooltip && !TooltipService.activeTooltip, function () {
      report("tooltip.owner-lifetime", true, null);
      var recent = FileChooserMemory.recentEntries;
      root.expectedRecentFolders = [recent[0].path].concat([0, 6, 5, 4, 3, 2, 1].map(i => aux + "/recent" + i), recent.slice(1, 3).map(entry => entry.path));
      mutate.command = ["timeout", "3", "python3", "-c", `
import json, pathlib, sys, xml.etree.ElementTree as ET
target, aux, memory = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), json.loads(sys.argv[3])
root = ET.Element('xbel')
for i in range(7):
    ET.SubElement(root, 'bookmark', href=(aux / ('recent' + str(i)) / 'removed.txt').as_uri(), modified=f'2099-01-{i + 1:02d}T00:00:00Z')
ET.SubElement(root, 'bookmark', href=(aux / 'recent0/another-removed.txt').as_uri(), modified='2099-01-08T00:00:00Z')
ET.SubElement(root, 'bookmark', href=(pathlib.Path(memory[0]['path']) / 'removed.txt').as_uri(), modified='2100-01-01T00:00:00Z')
ET.SubElement(root, 'bookmark', href=(aux / 'missing-recent/file.txt').as_uri(), modified='2200-01-01T00:00:00Z')
ET.ElementTree(root).write(target, encoding='unicode')
`, Quickshell.env("XDG_DATA_HOME") + "/recently-used.xbel", aux, JSON.stringify(recent)];
      mutate.running = true;
    });
      step(() => !mutate.running, function () {
      FilePlaces.refresh();
    });
      step(() => !FilePlaces.loading && FilePlaces.recentFolders.some(entry => entry.path === aux + "/recent0"), function () {
      var paths = FilePlaces.recentFolders.map(entry => entry.path);
      same("places.recent-folders-merge-order", paths, root.expectedRecentFolders);
      report("places.recent-folders-dedup", paths.filter((path, i) => paths.indexOf(path) === i).length === paths.length, paths);
      report("places.recent-folders-missing", !paths.includes(aux + "/missing-recent"), paths);
      same("places.recent-folders-limit", paths.length, 10);
      report("places.recent-folders-directories", FilePlaces.recentFolders.every(entry => entry.directory === true), FilePlaces.recentFolders);
      fileBrowser.sortKey = "name";
      fileBrowser.sortDescending = false;
      fileBrowser.showHidden = false;
      fileBrowser.navigate(base);
    });
      step(ready, function () {
      selection.selectable = "files";
      selection.multiple = true;
      var alpha = fileBrowser.indexOfPath(base + "/Alpha.txt");
      var second = fileBrowser.indexOfPath(base + "/item2.txt");
      selection.click(alpha, Qt.NoModifier);
      selection.click(second, Qt.ControlModifier);
      selection.click(alpha, Qt.ControlModifier);
      same("selection.ctrl-toggle-removes", selection.selectedPaths, [base + "/item2.txt"]);
      selection.click(alpha, Qt.ControlModifier);
      report("selection.ctrl-toggle-adds", selection.selectedPaths.length === 2 && selection.selectedPaths.includes(base + "/Alpha.txt"), selection.selectedPaths);
      selection.moveTo(fileBrowser.count - 1, false);
      selection.moveTo(alpha, true);
      same("selection.anchor-stable-range", selection.selectedPaths, ["Alpha.txt", "item2.txt", "item10.png"].map(name => base + "/" + name));
      selection.moveTo(fileBrowser.count - 2, true);
      same("selection.range-shrinks-from-anchor", selection.selectedPaths, [base + "/item2.txt", base + "/item10.png"]);
      selection.selectable = "folders";
      selection.moveTo(0, false);
      selection.moveTo(fileBrowser.count - 1, true);
      same("selection.folder-range-kinds", selection.selectedPaths, [base + "/empty", base + "/folder"]);
      selection.multiple = false;
      selection.selectable = "files";
      selection.moveTo(alpha, false);
      selection.moveTo(fileBrowser.count - 1, true);
      selection.selectAll();
      same("selection.single-range-keeps-one", selection.selectedPaths, [base + "/item10.png"]);
      same("browser.path-index-no-prototype-keys", fileBrowser.indexOfPath("constructor"), -1);
      var changed = root.selectionChanges;
      fileBrowser.listingChanged();
      same("selection.revalidation-noop", root.selectionChanges, changed);
    });
      ExtensionCases.build(root, PortalPaths, FileTypes, FileChooserMemory);
      NavigationCases.build(root, fileBrowser, selection);
      PathCases.build(root, PortalPaths, FileChooserMemory, pathCompletion, fileBrowser);
      PathLayoutCases.build(root, breadcrumbSample, Style);
      buildArtworkMarkTests();
      OperationCases.build(root, PortalPaths, OperationState);
      OperationFileCases.build(root, PortalPaths, I18n);
      ViewCases.build(root, PortalPaths, FileChooserMemory);
      ListingCases.build(root, fileBrowser, selection, Files, PortalPaths, FileTypes, FilePlaces);
    }

      Component.onCompleted: {
      step(() => breadcrumbHeader.status === Loader.Ready, function () {
      same("breadcrumbs.settings-ready", [Settings.isLoaded, I18n.isLoaded, typeof Settings.data.ui.fontDefault], [true, true, "string"]);
    });
      if (Quickshell.env("FILECHOOSER_UNIT_RELOAD") === "1") {
      step(() => FileChooserMemory.ready, function () {
      same("memory.reload-app", FileChooserMemory.folderFor("app.a"), aux + "/memory0");
      // The escaped-path requests finish successfully after the memory tests.
      same("memory.reload-shared", FileChooserMemory.folderFor(""), aux + "/escaped/a b/c d");
      same("memory.reload-preferences", FileChooserMemory.preferences.view, "list");
      report("memory.reload-missing-hidden", !FileChooserMemory.recentLocations.includes(aux + "/memory9"), FileChooserMemory.recentLocations);
      createRequest("open", {
      current_folder: PortalPaths.encodeBytePath(base).bytes
    }, "unit.views.reload");
    });
      step(() => requestReady(), function () {
      var v = request.viewSettings;
      same("views.reload-process-consumer", v ? [v.mode, v.zooms, v.thumbnails, v.dialogWidth, v.dialogHeight] : null, ["list",
      {
      grid: 4,
      compact: 2,
      list: 3
    },
      false, 1180, 720]);
      same("views.reload-process-columns", v ? v.columnShares : null, FileChooserMemory.preferences.views ? FileChooserMemory.preferences.views.columns : []);
      request.cancel();
    });
    } else {
      buildQueueEntranceTests();
      buildQueueTests();
      buildViewUnloadTests();
      buildCompletionLifetimeTests();
      buildPresentationTests();
      buildTranslucencyTests();
      buildTests();
      buildEmbeddedTests();
      LocationCases.build(root, PortalPaths, LocalPaths, FileChooserMemory, FilePlaces, preview, locationPresentation, pathCompletion);
    }
    }

      Timer {
      interval: 100
      running: true
      repeat: true
      onTriggered: {
      if (++root.ticks > 100) {
      root.report("watchdog", false, {
      phase: root.phase,
      status: fileBrowser.status,
      error: fileBrowser.errorText,
      requestError: root.request ? root.request.errorText : "",
      requestStatus: root.request ? root.request.browser.status : "",
      names: root.names()
    });
      Qt.exit(2);
    }
      if (root.phase >= root.steps.length) {
      Logger.i("FileChooserUnits", "FILECHOOSER_UNITS|" + JSON.stringify({
      complete: true
    }));
      Qt.exit(0);
    } else if (root.steps[root.phase].wait()) {
      stop();
      try {
      root.steps[root.phase].run();
    } finally {
      start();
    }
      root.phase++;
      root.ticks = 0;
    }
    }
    }
    }
