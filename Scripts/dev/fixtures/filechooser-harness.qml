import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "../../../Helpers/PortalPaths.js" as PortalPaths
import "filechooser-preview-samples.js" as PreviewSamples
import qs.Commons
import qs.Modules.FileChooser
import qs.Services.Files
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  property var touchSequence: null
  TestEvent {
    id: nativeTouch
  }
  readonly property string base: Quickshell.env("FILECHOOSER_UI_ROOT")
  property var request: null
  property var replies: []
  property var imagePresentationSamples: []
  property bool outsideEnabled: false
  property bool barPanelOpen: false
  property int outsideClicks: 0
  property string wallpaperFolder: ""
  QtObject {
    id: wallpaperCapability
    property var calls: []
    property string favoriteAppearance: "light"
    property bool favoriteLinkedAppearances: false
    function favorite(path) {
      return null;
    }
    function setFavorite(path, on) {
      calls = calls.concat([
                             {
                               path: path,
                               on: on
                             }
                           ]);
    }
  }
  Loader {
    id: wallpaperWindow
    active: root.wallpaperFolder !== ""
    sourceComponent: FloatingWindow {
      visible: true
      implicitWidth: 900
      implicitHeight: 650
      title: "Wallpaper favorite input fixture"
      FolderBrowser {
        anchors.fill: parent
        rootPath: root.wallpaperFolder
        mimeType: "image/*"
        viewMode: "list"
        navigationApi: wallpaperCapability
        fileAccessoryWidth: Style.baseWidgetSize * 3
        fileAccessory: Component {
          NWallpaperFavorite {
            wallpaper: wallpaperCapability
          }
        }
      }
    }
  }
  function wallpaperSnapshot() {
    var window = wallpaperWindow.item, listing = null, stars = [];
    function visit(node) {
      if (!node || node.visible === false)
        return;
      if (node instanceof FileListing)
        listing = node;
      if (node.objectName === "wallpaperFavoriteButton") {
        var p = node.mapToGlobal(0, 0);
        stars.push({
                     x: p.x,
                     y: p.y,
                     width: node.width,
                     height: node.height
                   });
      }
      for (var child of Array.from(node.children || []))
        visit(child);
    }
    if (window)
      visit(window.contentItem);
    var screen = window?.screen;
    var viewport = listing ? listing.controlGeometry().viewport : null;
    var origin = listing ? listing.mapToGlobal(0, 0) : Qt.point(0, 0);
    return {
      ready: !!listing && listing.request.browser.status === "ready" && listing.request.browser.listingSettled,
      count: listing?.request.browser.count ?? 0,
      selected: listing?.request.selection.selectedPaths ?? [],
      viewport: viewport ? {
                             x: origin.x + viewport.x - (screen?.x ?? 0),
                             y: origin.y + viewport.y - (screen?.y ?? 0),
                             width: viewport.width,
                             height: viewport.height
                           } : null,
      stars: stars.map(star => Object.assign({}, star, {
                                               x: star.x - (screen?.x ?? 0),
                                               y: star.y - (screen?.y ?? 0)
                                             })),
      calls: wallpaperCapability.calls,
      windowOrigin: window ? window.contentItem.mapToGlobal(0, 0) : null,
      scroll: listing ? listing.scrollState() : {}
    };
  }
  Loader {
    active: root.outsideEnabled
    sourceComponent: PanelWindow {
      anchors {
        top: true
        left: true
        right: true
      }
      implicitHeight: root.barPanelOpen ? 120 : 40
      color: "transparent"
      WlrLayershell.namespace: "atmosphera-filechooser-test-bar"
      WlrLayershell.layer: WlrLayer.Top
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      WlrLayershell.exclusionMode: ExclusionMode.Ignore
      Rectangle {
        width: parent.width
        height: 40
        color: "#303030"
      }
      ChooserButton {
        width: 100
        height: 40
        text: "Test bar"
        onClicked: root.barPanelOpen = !root.barPanelOpen
      }
      Rectangle {
        x: 0
        y: 40
        width: 240
        height: 80
        visible: root.barPanelOpen
        color: "#505050"
      }
    }
  }
  Loader {
    id: outsideWindow
    active: root.outsideEnabled
    sourceComponent: FloatingWindow {
      visible: true
      implicitWidth: 1000
      implicitHeight: 700
      title: "File chooser click-through target"
      Rectangle {
        anchors.fill: parent
        color: "#404040"
        MouseArea {
          anchors.fill: parent
          onClicked: root.outsideClicks++
        }
      }
    }
  }
  function outsideState() {
    var item = outsideWindow.item?.contentItem;
    var p = item ? item.mapToGlobal(0, 0) : Qt.point(0, 0);
    var screen = windowLoader.item?.screen;
    return {
      barOpen: barPanelOpen,
      clicks: outsideClicks,
      window: {
        x: p.x - (screen?.x ?? 0),
        y: p.y - (screen?.y ?? 0),
        width: item?.width ?? 0,
        height: item?.height ?? 0
      }
    };
  }
  function popupFrames() {
    var result = [], seen = new Set(), window = windowLoader.item;
    function visit(node) {
      if (!node || seen.has(node))
        return;
      seen.add(node);
      if (node instanceof ChooserPopup && node.visible) {
        var r = node.contentItem.mapToItem(window.contentItem, -node.leftPadding, -node.topPadding, node.width, node.height);
        var anchor = node.opensAtPoint ? null : node.parent.mapToItem(window.contentItem, 0, 0, node.parent.width, node.parent.height);
        result.push({
                      x: r.x,
                      y: r.y,
                      width: r.width,
                      height: r.height,
                      control: anchor ? {
                                          x: anchor.x,
                                          y: anchor.y,
                                          width: anchor.width,
                                          height: anchor.height
                                        } : null
                    });
      }
      for (var child of Array.from(node.data || []).concat(Array.from(node.children || [])))
        visit(child);
      if (node.popup)
        visit(node.popup);
      if (node.contentItem)
        visit(node.contentItem);
    }
    if (window)
      visit(window.contentItem);
    return result;
  }
  property var iconMountFixture: null
  property bool tracingScroll: false
  property var scrollFrames: []
  property var scrollClock: null
  FrameAnimation {
    running: root.tracingScroll
    onTriggered: root.scrollFrames.push({
                                          time: root.scrollClock.wallMs(),
                                          cpuMs: root.scrollClock.cpuMs(),
                                          frameMs: frameTime * 1000,
                                          view: windowLoader.item.scrollState()
                                        })
  }
  Connections {
    target: FileTypes
    function on_MountsChanged() {
      // The mixed-icon test substitutes mount data, not a real remote mount.
      // Keep that input deterministic across the normal mount refresh timer.
      if (root.iconMountFixture !== null && JSON.stringify(FileTypes._mounts) !== JSON.stringify(root.iconMountFixture))
        FileTypes._mounts = root.iconMountFixture;
    }
  }
  function sampleImagePresentation() {
    var window = windowLoader.item;
    var renderer = window?.previewRenderer;
    var image = Array.from(renderer?.children || []).find(child => child instanceof AtmoImage);
    if (image && PreviewSamples.needsSample(imagePresentationSamples, window.previewMotion.running))
      imagePresentationSamples = imagePresentationSamples.concat([
                                                                   {
                                                                     state: image.imageState,
                                                                     paintedWidth: image.paintedWidth,
                                                                     paintedHeight: image.paintedHeight,
                                                                     sourceWidth: image.decodedSize.width,
                                                                     sourceHeight: image.decodedSize.height,
                                                                     frameWidth: image.width,
                                                                     frameHeight: image.height,
                                                                     sheetWidth: window.previewMotion.geometry.width,
                                                                     sheetHeight: window.previewMotion.geometry.height,
                                                                     growing: window.previewMotion.running
                                                                   }
                                                                 ]);
  }
  Timer {
    interval: 16
    repeat: true
    running: !!windowLoader.item && windowLoader.item.quickLookOpen && windowLoader.item.preview.kind === "image"
    onRunningChanged: if (running)
                        root.imagePresentationSamples = []
    onTriggered: root.sampleImagePresentation()
  }
  Component {
    id: requests
    FileRequest {}
  }
  Loader {
    id: windowLoader
    active: root.request !== null
    sourceComponent: FileChooserWindow {
      request: root.request
    }
  }
  function open(mode) {
    windowLoader.active = false;
    if (request)
      request.destroy();
    replies = [];
    var options = {
      title: mode === "save" ? "Save field notes" : "Choose a file",
      current_folder: PortalPaths.encodeBytePath(mode === "empty" ? base + "/Empty" : base).bytes,
      multiple: mode !== "save",
      current_name: "Field notes.md",
      accept_label: mode === "save" ? "Save" : "Upload",
      filters: [["All files", [[0, "*"]]], ["Images", [[1, "image/*"]]], ["Text", [[0, "*.md"], [0, "*.txt"]]]],
      choices: [["quality", "Quality", [["original", "Original"], ["compact", "Compact"]], "original"], ["metadata", "Keep metadata", [], "true"]]
    };
    request = requests.createObject(root, {
                                      method: mode === "save" ? "save" : "open",
                                      options: options,
                                      appId: "dev.filechooser"
                                    });
    request.finished.connect((response, results) => {
      root.replies = root.replies.concat([
                                           {
                                             response: response,
                                             results: results
                                           }
                                         ]);
    });
    windowLoader.active = true;
  }
  function snapshot() {
    var window = windowLoader.item;
    var selected = request ? request.selection : null;
    var entry = request ? request.browser.entry(selected.cursor) : null;
    return JSON.stringify({
                            ready: !!request && request.browser.status === "ready" && request.browser.listingSettled,
                            status: request ? request.browser.status : "",
                            path: request ? request.browser.currentPath : "",
                            error: request ? request.errorText || request.browser.errorText : "",
                            count: request ? request.browser.count : 0,
                            names: request ? Array.from({
                                                          length: request.browser.count
                                                        }, (_, i) => request.browser.entry(i).name) : [],
                            recentLocations: FileChooserMemory.recentLocations,
                            places: FilePlaces.places,
                            placesLoading: FilePlaces.loading,
                            placesState: window && window.placesState ? window.placesState() : {},
                            recentFiles: FilePlaces.recentFiles,
                            recentFolders: FilePlaces.recentFolders,
                            recentRows: window ? window.recentRows() : [],
                            removable: FilePlaces.removable,
                            cursor: selected ? selected.cursor : -1,
                            name: entry ? entry.name : "",
                            selected: selected ? selected.selectedPaths : [],
                            view: request ? request.viewMode : "",
                            views: window && typeof window.viewState === "function" ? window.viewState() : {},
                            scroll: window ? window.scrollState() : {},
                            sort: request ? request.browser.sortKey : "",
                            descending: request ? request.browser.sortDescending : false,
                            filter: request && request.currentFilter ? request.currentFilter[0] : "",
                            filterText: request ? request.browser.filterText || "" : "",
                            saveFilterText: request ? request.browser.saveFilterText || "" : "",
                            saveFilterEnabled: request ? request.saveFilterEnabled === true : false,
                            autoExtension: request ? request.autoExtension === true : false,
                            preferredSuffix: request ? request.preferredSuffix || "" : "",
                            creatingFolder: request ? request.browser.creatingFolder === true : false,
                            createFolderError: request ? request.browser.createFolderError || "" : "",
                            folderEditor: window && window.folderEditorState ? window.folderEditorState() : {},
                            operations: window && window.operationState ? window.operationState() : {},
                            choices: request ? request.choiceValues : {},
                            layoutGeometry: window ? window.layoutGeometry() : {},
                            popupFrames: root.popupFrames(),
                            outside: root.outsideState(),
                            appName: request ? request.appName : "",
                            appIcon: request ? request.appIcon : "",
                            appOptionsLabel: request ? request.appOptionsLabel : "",
                            bottomGeometry: window ? window.bottomGeometry : {},
                            choicesFit: window ? window.choiceValuesFit() : false,
                            dropdownsFit: window ? window.dropdownValuesFit() : false,
                            thumbnails: window ? window.thumbnailState() : {},
                            icons: window ? window.iconState() : [],
                            palette: {
                              primary: AtmoColor.mPrimary.toString(),
                              standout: AtmoColor.mStandout.toString(),
                              surface: AtmoColor.mSurface.toString()
                            },
                            hidden: request ? request.browser.showHidden : false,
                            saveName: request ? request.saveName : "",
                            replace: request ? request.pendingReplace : "",
                            question: window ? window.questionState() : null,
                            emptyState: window ? window.emptyState() : null,
                            settled: request ? request.settled : false,
                            focus: window ? window.focusArea : "",
                            focusedControl: window ? window.focusedControl : "",
                            nativeActive: !!window && window.contentItem.Window.active,
                            motion: window ? window.previewMotion : {},
                            nameSelection: window ? window.nameSelection : [],
                            columnGeometry: window ? window.columnGeometry : {},
                            choiceCenters: window ? window.choiceGeometry() : [],
                            breadcrumbGaps: window ? window.breadcrumbGeometry() : [],
                            breadcrumbText: window ? window.breadcrumbText : [],
                            pathEntry: window && window.pathEntryState ? window.pathEntryState() : {},
                            selectionCountVisible: window ? window.selectionCountVisible : false,
                            omittedItemCount: window ? window.omittedItemCount : 0,
                            localeName: Qt.locale().name,
                            interfaceScale: Style.uiScaleRatio,
                            memorySavePending: FileChooserMemory.savePending,
                            preview: window ? window.quickLookOpen : false,
                            previewFrame: window && window.quickLookOpen ? window.previewState() : null,
                            playback: window ? window.playbackState : {},
                            transportGeometry: window ? window.transportGeometry() : [],
                            pathEditing: window ? window.pathEditing : false,
                            kind: window ? window.preview.kind : "",
                            previewStatus: window ? window.preview.status : "",
                            previewText: window ? window.preview.text.slice(0, 100) : "",
                            pdfAvailable: window ? window.preview.pdfAvailable : false,
                            rendered: window && window.previewRenderer ? window.previewRenderer.previewState : "",
                            imagePresentationSamples: root.imagePresentationSamples,
                            previewPixelFrame: window ? PreviewSamples.pixelFrame(window.previewRenderer, window.contentItem) : null,
                            frames: window && window.previewRenderer && window.preview.kind === "animatedImage" ? window.previewRenderer.frames : 0,
                            position: window && window.previewRenderer && ["video", "audio"].includes(window.preview.kind) ? window.previewRenderer.position : -1,
                            replies: replies
                          });
  }
  FileView {
    path: Quickshell.shellDir + "/builtin/plugins/atmosphera-icons/icons.json"
    onLoaded: IconRegistry.register("dev:atmosphera-icons", JSON.parse(text()), Quickshell.shellDir + "/builtin/plugins/atmosphera-icons")
  }
  Component.onCompleted: {
    ImageCacheService.init(); // as the shell does at startup
    Qt.callLater(() => open("open"));
  }
  IpcHandler {
    target: "filechooserHarness"
    function open(mode: string): void {
      root.open(mode);
    }
    function openRequest(method: string, appId: string, options: string): void {
      windowLoader.active = false;
      if (root.request)
        root.request.destroy();
      root.replies = [];
      root.request = requests.createObject(root, {
                                             method: method,
                                             appId: appId,
                                             options: JSON.parse(options)
                                           });
      root.request.finished.connect((response, results) => {
        root.replies = root.replies.concat([
                                             {
                                               response: response,
                                               results: results
                                             }
                                           ]);
      });
      windowLoader.active = true;
    }
    function state(): string {
      return root.snapshot();
    }
    function wallpaperOpen(path: string): void {
      windowLoader.active = false;
      root.wallpaperFolder = path;
    }
    function wallpaperState(): string {
      return JSON.stringify(root.wallpaperSnapshot());
    }
    function outsideTargets(value: bool): void {
      root.outsideEnabled = value;
      root.barPanelOpen = false;
      root.outsideClicks = 0;
    }
    // Split Qt mouse delivery lets the walk inspect disk bytes, send Escape
    // and publish an external edit while a genuine mouse grab remains held.
    // No product drag method is called by these test steps.
    function placePointer(kind: string, x: real, y: real): void {
      var item = windowLoader.item.contentItem;
      if (kind === "press")
        nativeTouch.mousePress(item, x, y, Qt.LeftButton, Qt.NoModifier, 0);
      else if (kind === "move")
        nativeTouch.mouseMove(item, x, y, 0, Qt.LeftButton, Qt.NoModifier);
      else if (kind === "release")
        nativeTouch.mouseRelease(item, x, y, Qt.LeftButton, Qt.NoModifier, 0);
    }
    function touchStart(x: real, y: real): void {
      root.touchSequence = nativeTouch.touchEvent(windowLoader.item.contentItem);
      root.touchSequence.press(0, windowLoader.item.contentItem, x, y).commit();
    }
    function touchMove(x: real, y: real): void {
      root.touchSequence.move(0, windowLoader.item.contentItem, x, y).commit();
    }
    function touchEnd(x: real, y: real): void {
      root.touchSequence.release(0, windowLoader.item.contentItem, x, y).commit();
      root.touchSequence = null;
    }
    function startScrollTrace(): void {
      if (!root.scrollClock)
        root.scrollClock = Qt.createQmlObject('import FileChooserTest 1.0; FrameClock {}', root, "scroll-frame-clock");
      Logger.i("ScrollTrace", "BEGIN " + root.request.viewMode);
      root.scrollFrames = [];
      root.tracingScroll = true;
    }
    function scrollTraceCount(): int {
      root.tracingScroll = false;
      Logger.i("ScrollTrace", "END " + root.request.viewMode);
      return root.scrollFrames.length;
    }
    function scrollTrace(offset: int, count: int): string {
      return JSON.stringify(root.scrollFrames.slice(offset, offset + count));
    }
    function scrollState(): string {
      var window = windowLoader.item;
      var geometry = window ? window.layoutGeometry() : null;
      return JSON.stringify({
                              ready: !!root.request && root.request.browser.status === "ready" && root.request.browser.listingSettled,
                              count: root.request ? root.request.browser.count : 0,
                              nativeActive: !!window && window.contentItem.Window.active,
                              view: root.request ? root.request.viewMode : "",
                              zoom: root.request ? root.request.viewSettings.zoom : -1,
                              cursor: root.request ? root.request.selection.cursor : -1,
                              selected: root.request ? root.request.selection.selectedPaths : [],
                              settled: root.request ? root.request.settled : false,
                              replies: root.replies,
                              operations: window ? window.operationState() : {},
                              layoutGeometry: geometry ? {
                                                           x: geometry.x,
                                                           y: geometry.y,
                                                           listing: geometry.listing,
                                                           entries: geometry.entries
                                                         } : {},
                              scroll: window ? window.scrollState() : {}
                            });
    }
    function visibleText(): string {
      var texts = [];
      function visit(node) {
        if (!node.visible)
          return;
        if (typeof node.text === "string" && node.text)
          texts.push(node.text);
        for (var i = 0; i < node.children.length; ++i)
          visit(node.children[i]);
      }
      visit(windowLoader.item.contentItem);
      return JSON.stringify(texts);
    }
    function list(): void {
      root.request.viewMode = "list";
      root.request.browser.sortKey = "modified";
      root.request.browser.sortDescending = true;
      windowLoader.item.focusListing();
    }
    function grid(): void {
      root.request.viewMode = "grid";
      windowLoader.item.focusListing();
    }
    function scrollView(mode: string): void {
      root.request.viewMode = mode;
      windowLoader.item.focusListing();
    }
    function scrollSelect(index: int): void {
      root.request.selection.moveTo(index, false, false);
      windowLoader.item.focusListing();
    }
    function focusListing(): void {
      windowLoader.item.focusListing();
    }
    function thumbnails(value: bool): void {
      if (root.request.viewSettings)
        root.request.viewSettings.thumbnails = value;
    }
    function panelWidth(width: real): void {
      windowLoader.item.preferredPanelWidth = width;
    }
    function panelHeight(height: real): void {
      windowLoader.item.preferredPanelHeight = height;
    }
    function interfaceScale(value: real): void {
      Settings.data.general.scaleRatio = value;
    }
    function preferredSize(width: real, height: real): void {
      root.request.viewSettings.setDialogSize(width, height);
    }
    function accept(): void {
      root.request.accept();
    }
    function failFolder(): void {
      root.request.browser.navigate(root.base + "/Missing");
    }
    function reducedMotion(value: bool): void {
      Settings.data.general.animationDisabled = value;
    }
    function iconMounts(text: string): void {
      root.iconMountFixture = FileTypes.parseMounts(text);
      FileTypes._mounts = root.iconMountFixture;
    }
    function refreshPlaces(): void {
      FilePlaces.refresh();
    }
    function quit(): void {
      Qt.quit();
    }
  }
}
