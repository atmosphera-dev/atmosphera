pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/WallpaperScan.js" as WallpaperScan
import "../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons

Singleton {
  id: root

  property var _lists: ({})
  property var _browsePaths: ({})
  property int scanningCount: 0
  readonly property bool scanning: scanningCount > 0
  signal entriesChanged(string screenName, int count)

  // Image entries are shared; only the panel asks for browse navigation rows
  // and its optional pool filter. Favorites lead in either appearance slot.
  function entries(screenName, poolId, withDirectories) {
    return WallpaperSelection.libraryEntries(_lists, screenName, poolId, withDirectories, Settings.data.wallpaper.viewMode, poolId ? WallpaperProviderRegistry.availablePools() : [], Settings.data.wallpaper.favorites);
  }

  // A directory-gated consumer can hide its rows without changing the shared list.
  function configuredWallpaperPaths(directory, screenName) {
    return WallpaperSelection.configuredWallpaperPaths(directory, screenName, root.entries);
  }

  function entry(path, isDirectory) {
    return WallpaperSelection.entry(path, isDirectory);
  }

  function currentPath(screenName, appearance) {
    return WallpaperSelection.currentPath(screenName, appearance, Settings.data.colorSchemes.darkMode, WallpaperService.getWallpaperPathForSlot);
  }

  // Capture target and appearance before the ticket starts. A remote entry
  // supplies retention and completion; it uses the same owner as a local one.
  function apply(entry, target) {
    return WallpaperSelection.apply(entry, target, Settings.data.colorSchemes.darkMode, WallpaperService);
  }

  function applyManual(entry, screenName, options) {
    return WallpaperSelection.applyManual(root, entry, screenName, Settings.data.wallpaper.setWallpaperOnAllMonitors, options);
  }

  function paths(screenName) {
    return WallpaperSelection.listPaths(_lists, screenName);
  }

  // -------------------------------------------------------------------
  // Browse mode helper functions
  // -------------------------------------------------------------------
  function getCurrentBrowsePath(screenName) {
    return WallpaperSelection.browsePath(_browsePaths[screenName], WallpaperService.getMonitorDirectory(screenName));
  }

  function setBrowsePath(screenName, path) {
    if (!screenName || !WallpaperSelection.canBrowse(screenName, path, WallpaperService.getMonitorDirectory(screenName)))
      return;
    _browsePaths = Object.assign({}, _browsePaths, {
                                   [screenName]: path
                                 });
    refreshScreen(screenName);
  }

  function navigateUp(screenName) {
    if (!screenName)
      return;
    const parentPath = WallpaperSelection.parentBrowsePath(getCurrentBrowsePath(screenName), WallpaperService.getMonitorDirectory(screenName));
    if (parentPath !== null)
      setBrowsePath(screenName, parentPath);
  }

  function navigateToRoot(screenName) {
    if (!screenName)
      return;
    var rootPath = WallpaperService.getMonitorDirectory(screenName);
    setBrowsePath(screenName, rootPath);
  }

  // Scan directory with optional directory listing (for browse mode)
  // callback receives { files: [], directories: [] }
  function scanDirectoryWithDirs(screenName, directory, callback) {
    if (!directory || directory === "") {
      callback({
                 files: [],
                 directories: []
               });
      return;
    }

    var result = {
      files: [],
      directories: []
    };
    var pendingScans = 2;

    function checkComplete() {
      pendingScans--;
      if (pendingScans === 0) {
        // Files are already sorted by _scanDirectoryInternal according to sortOrder setting
        // Only sort directories alphabetically
        result.directories.sort();
        callback(result);
      }
    }

    // Scan for files
    _scanDirectoryInternal(screenName, directory, false, function collectFiles(files) {
      result.files = files;
      checkComplete();
    });

    // Scan for directories
    _scanForDirectories(directory, function collectDirectories(dirs) {
      result.directories = dirs;
      checkComplete();
    });
  }

  function _scanForDirectories(directory, callback) {
    var findArgs = ["find", "-L", directory, "-maxdepth", "1", "-mindepth", "1", "-type", "d", "-print0"];
    var processObject = directoryScanComponent.createObject(root, {
                                                              command: findArgs
                                                            });

    function handleDirectoryExit(exitCode) {
      const dirs = exitCode === 0 ? WallpaperScan.directoryPaths(processObject.stdout.text, Settings.data.wallpaper.showHiddenFiles) : [];
      callback(dirs);
      processObject.destroy();
    }
    processObject.exited.connect(handleDirectoryExit);
    processObject.running = true;
    return {
      cancel: function cancelDirectoryScan() {
        processObject.exited.disconnect(handleDirectoryExit);
        processObject.running = false;
        processObject.destroy();
      }
    };
  }

  // -------------------------------------------------------------------
  // Publication belongs to a captured refresh group, never an individual find.
  // Browse-only callers own independent processes and cannot retire this group.
  property var _wallpaperListScans: ({})

  Component {
    id: directoryScanComponent
    Process {
      stdout: StdioCollector {}
      stderr: StdioCollector {}
    }
  }

  function _retireWallpaperListScan(screenName) {
    var scan = _wallpaperListScans[screenName];
    if (!scan)
      return;
    delete _wallpaperListScans[screenName];
    --scanningCount;
    for (const job of scan.jobs)
      job.cancel();
  }

  function _publishWallpaperList(screenName, files, directories) {
    _lists = WallpaperScan.publishedLists(_lists, screenName, files, directories);
    entriesChanged(screenName, files.length);
  }

  function _startWallpaperListScan(screenName, directories, browseDirectory) {
    _retireWallpaperListScan(screenName);
    var scan = {
      pending: directories.length + (browseDirectory ? 1 : 0),
      directories: [],
      results: [],
      jobs: []
    };
    _wallpaperListScans[screenName] = scan;
    ++scanningCount;
    function finishOne() {
      const merged = WallpaperScan.finishScan(scan, root._wallpaperListScans[screenName]);
      if (merged === null)
        return;
      delete root._wallpaperListScans[screenName];
      --root.scanningCount;
      root._publishWallpaperList(screenName, merged, scan.directories);
    }
    if (browseDirectory) {
      const job = _scanForDirectories(browseDirectory, function collectDirectories(dirs) {
        scan.directories = dirs.sort();
        finishOne();
      });
      scan.jobs.push(job);
    }
    directories.forEach(function startFileScan(directory, index) {
      const job = root._scanDirectoryInternal(screenName, directory.path, directory.recursive, function collectFiles(files) {
        scan.results[index] = files;
        finishOne();
      });
      if (job)
        scan.jobs.push(job);
    });
  }

  function resetBrowsePaths() {
    _browsePaths = {};
  }

  function refreshAfterDirectoryChange(screenNames) {
    _browsePaths = WallpaperSelection.forgetBrowsePaths(_browsePaths, screenNames);
    refresh();
  }

  function refresh() {
    for (const name of Object.keys(_wallpaperListScans))
      _retireWallpaperListScan(name);
    const screens = Quickshell.screens;
    _lists = WallpaperScan.retainScreens(_lists, screens);
    for (const screen of screens)
      refreshScreen(screen.name);
  }

  function refreshScreen(screenName) {
    const mode = Settings.data.wallpaper.viewMode;
    const browse = mode === "browse";
    const plan = WallpaperScan.plan(mode, browse ? "" : WallpaperService.getMonitorDirectory(screenName), browse ? getCurrentBrowsePath(screenName) : "", WallpaperProviderRegistry.getActivePools(screenName));
    _startWallpaperListScan(screenName, plan.directories, plan.browseDirectory);
  }

  function _scanDirectoryInternal(screenName, directory, recursive, callback) {
    if (!directory || directory === "") {
      Logger.w("Wallpaper", "Empty directory for", screenName);
      if (callback)
        callback([]);
      return null;
    }
    Logger.i("Wallpaper", "Starting scan for", screenName, "in", directory, "recursive:", recursive);

    var processObject = directoryScanComponent.createObject(root, {
                                                              command: WallpaperScan.findCommand(directory, recursive, ImageCacheService.imageFilters)
                                                            });
    var ticket = {
      process: processObject,
      cancel: function cancelFileScan() {
        if (!ticket.process)
          return;
        ticket.process.exited.disconnect(handleFileExit);
        ticket.process.running = false;
        ticket.process.destroy();
        ticket.process = null;
      }
    };

    function handleFileExit(exitCode) {
      Logger.d("Wallpaper", "Process exited with code", exitCode, "for", screenName);

      var files = [];
      if (exitCode === 0) {
        files = WallpaperScan.scanPaths(processObject.stdout.text, Settings.data.wallpaper.showHiddenFiles, Settings.data.wallpaper.sortOrder);
      } else {
        Logger.w("Wallpaper", "Scan failed for", screenName, "exit code:", exitCode, "(directory might not exist)");
      }

      // Clean up
      ticket.process = null;
      if (callback)
        callback(files);
      processObject.destroy();
    }

    processObject.exited.connect(handleFileExit);
    Logger.d("Wallpaper", "Starting process for", screenName);
    processObject.running = true;
    return ticket;
  }
}
