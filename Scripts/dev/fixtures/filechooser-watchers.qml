import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Files

ShellRoot {
  id: root

  property var browser: null

  SettingsBootstrap {}

  Component {
    id: browserFactory
    FileBrowser {}
  }

  Connections {
    target: FilePlaces
    function onRefreshed() {
      console.log("PLACES-WATCH: " + JSON.stringify({
                                                      places: FilePlaces.places,
                                                      favorites: FilePlaces.favorites,
                                                      recent: FilePlaces.recentFiles,
                                                      xdg: FilePlaces.xdgFolders
                                                    }));
    }
  }

  IpcHandler {
    target: "fileWatchTest"

    function volumeNotice(): void {
      FileVolumes._publish({});
    }

    function browse(path: string): void {
      if (!root.browser)
        root.browser = browserFactory.createObject(root);
      root.browser.navigate(path);
    }

    function openFolder(): string {
      return root.browser?.status === "ready" ? root.browser.currentPath : "";
    }
  }

  Component.onCompleted: {
    FileTypes.folderKind(FilePlaces.home);
  }
}
