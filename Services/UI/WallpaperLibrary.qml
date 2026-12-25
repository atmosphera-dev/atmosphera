pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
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

  // Favorites lead in either appearance slot. Folder browsing is owned by
  // Local Disk; this list serves the carousel and directory-based consumers.
  function entries(screenName) {
    return WallpaperSelection.libraryEntries(_lists, screenName, Settings.data.wallpaper.favorites);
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

  // Run one find. complete receives the parsed paths, or none after a failure,
  // unless the returned ticket was cancelled first.
  function _startScan(command, parse, complete) {
    const ticket = WallpaperScan.createTicket();
    const child = OwnedProcess.run(root, command, null, function finishFind(result) {
      if (!WallpaperScan.settleTicket(ticket))
        return;
      if (!result.success)
        Logger.w("Wallpaper", "Scan failed:", result.error, "(directory might not exist)");
      complete(result.success ? parse(result.stdout) : []);
    });
    WallpaperScan.adoptProcess(ticket, child);
    return ticket;
  }

  function _scanForDirectories(directory, callback) {
    const showHidden = Settings.data.wallpaper.showHiddenFiles;
    return _startScan(["find", "-L", directory, "-maxdepth", "1", "-mindepth", "1", "-type", "d", "-print0"], output => WallpaperScan.directoryPaths(output, showHidden), callback);
  }

  // -------------------------------------------------------------------
  // Publication belongs to a captured refresh group, never an individual find.
  // Browse-only callers own independent processes and cannot retire this group.
  property var _wallpaperListScans: ({})

  function _retireWallpaperListScan(screenName) {
    var scan = _wallpaperListScans[screenName];
    if (!scan)
      return;
    delete _wallpaperListScans[screenName];
    --scanningCount;
    for (const job of scan.jobs)
      WallpaperScan.cancelTicket(job);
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
    // A find that ends while it starts can publish, and so replace this scan.
    function own(job) {
      if (root._wallpaperListScans[screenName] === scan)
        scan.jobs.push(job);
      else
        WallpaperScan.cancelTicket(job);
    }
    if (browseDirectory) {
      own(_scanForDirectories(browseDirectory, function collectDirectories(dirs) {
        scan.directories = dirs.sort();
        finishOne();
      }));
    }
    directories.forEach(function startFileScan(directory, index) {
      if (root._wallpaperListScans[screenName] !== scan)
        return;
      const job = root._scanDirectoryInternal(screenName, directory.path, directory.recursive, function collectFiles(files) {
        scan.results[index] = files;
        finishOne();
      });
      if (job)
        own(job);
    });
  }

  function resetBrowsePaths() {
    _browsePaths = {};
  }

  function refreshAfterDirectoryChange(screenNames) {
    _browsePaths = WallpaperSelection.forgetBrowsePaths(_browsePaths, screenNames);
    refresh();
  }

  // Outputs whose own folder changed. The old rows go first, so nothing can
  // pick from them while the new folder is being read.
  function reloadScreens(screenNames) {
    _browsePaths = WallpaperSelection.forgetBrowsePaths(_browsePaths, screenNames);
    _lists = WallpaperSelection.forgetBrowsePaths(_lists, screenNames);
    for (const name of screenNames)
      refreshScreen(name);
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
    const plan = WallpaperScan.plan(mode, browse ? "" : WallpaperService.getMonitorDirectory(screenName), browse ? getCurrentBrowsePath(screenName) : "");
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

    const showHidden = Settings.data.wallpaper.showHiddenFiles;
    const sortOrder = Settings.data.wallpaper.sortOrder;
    return _startScan(WallpaperScan.findCommand(directory, recursive, ImageCacheService.imageFilters), output => WallpaperScan.scanPaths(output, showHidden, sortOrder), files => {
      if (callback)
        callback(files);
    });
  }
}
