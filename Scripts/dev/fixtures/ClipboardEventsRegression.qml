import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Launcher
import qs.Services.Keyboard

ShellRoot {
  id: root

  property int phase: 0
  readonly property string probe: Quickshell.env("CLIPBOARD_TEST_PROBE")

  Component.onCompleted: ClipboardService.autoWatch = false

  function runAction(action): void {
    mutation.command = ["python3", root.probe, action];
    mutation.running = true;
  }

  function observeList(): void {
    const items = ClipboardService.items;
    if (phase === 0 && items.length === 0) {
      phase = 1;
      console.info("CLIPBOARD_EVENTS: initial list");
      runAction("store");
    } else if (phase === 1 && items[0]?.preview === "stored independently") {
      phase = 2;
      console.info("CLIPBOARD_EVENTS: external store");
      runAction("replace");
    } else if (phase === 2 && items.some(item => item.isImage) && items.some(item => item.preview === "replacement database")) {
      phase = 3;
      console.info("CLIPBOARD_EVENTS: atomic replacement");
      const image = items.find(item => item.isImage);
      preview.currentItem = {
        clipboardId: "999999",
        isImage: true,
        mime: "image/png"
      };
      preview.currentItem = {
        clipboardId: image.id,
        isImage: true,
        mime: "image/png"
      };
    }
  }

  function observePreview(): void {
    if (phase !== 3 || !preview.imageDataUrl.startsWith("data:image/png;base64,"))
      return;
    phase = 4;
    const selected = preview.currentItem;
    preview.currentItem = null;
    preview.currentItem = selected;
    if (preview.imageDataUrl === "" || preview.loadingFullContent)
      throw new Error("Cached image was not displayed synchronously");
    preview.currentItem = {
      clipboardId: "999998",
      isImage: true,
      mime: "image/png"
    };
  }

  function observeFailure(): void {
    if (phase === 4 && preview.currentItem?.clipboardId === "999998" && !preview.loadingFullContent) {
      if (preview.imageDataUrl !== "")
        throw new Error("Failed decoder published image data");
      phase = 5;
      runAction("idle");
    }
  }

  Connections {
    target: ClipboardService
    function onListCompleted() {
      root.observeList();
    }
  }

  ClipboardPreview {
    id: preview
    onImageDataUrlChanged: Qt.callLater(root.observePreview)
    onLoadingFullContentChanged: Qt.callLater(root.observeFailure)
  }

  Process {
    id: mutation
    stderr: SplitParser {
      onRead: data => console.error(data)
    }
    onExited: code => {
      if (code === 0 && root.phase === 5) {
        console.info("CLIPBOARD_EVENTS: PASS");
        Qt.quit();
      }
    }
  }
}
