pragma Singleton

import QtCore as Core
import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/ImageTypes.js" as ImageTypes
import "../../Helpers/PortalPaths.js" as PortalPaths
import "FileIconColors.js" as IconColors
import "FileMimeData.js" as MimeData
import "FileSaveNames.js" as SaveNames
import qs.Commons

Singleton {
  id: root

  // The shared MIME database supplies name matching, including application/*
  // types. Preview support is deliberately narrower than file filtering.
  // Every table of every data folder is replaced together.
  property var _mime: MimeData.merge([])
  property var _mimeLoad: null
  readonly property bool mimeLoading: _mimeLoad !== null
  signal filtersChanged

  // Role ownership is independent of classification, drawing and tone generation.
  readonly property color folderRole: AtmoColor.mPrimary
  readonly property color networkRole: AtmoColor.mStandout
  readonly property color mediaRole: AtmoColor.mPrimary
  readonly property color textRole: AtmoColor.mSecondary
  readonly property color restRole: AtmoColor.mTertiary
  readonly property color archiveRole: AtmoColor.mStandout
  // The approved light audio mark needs the deeper end of the media tones.
  readonly property var groups: ({
                                   media: ["audio", "video", "image"],
                                   text: ["text", "markdown", "pdf", "document", "spreadsheet", "presentation", "ebook", "web", "code", "data"],
                                   rest: ["executable", "disk", "font", "unknown"],
                                   archives: ["zip", "tar", "gzip", "xz", "bzip", "zstd", "sevenzip", "rar", "archive"]
                                 })
  readonly property var extensions: ({
                                       image: ImageTypes.extensions,
                                       video: "mp4 mkv webm mov avi m4v mpeg mpg",
                                       audio: "mp3 flac wav ogg opus m4a aac aiff",
                                       text: "txt log rst",
                                       markdown: "md markdown mdx",
                                       pdf: "pdf",
                                       document: "odt doc docx pages rtf",
                                       spreadsheet: "csv tsv ods xls xlsx xlsm",
                                       presentation: "odp ppt pptx key",
                                       ebook: "epub mobi azw azw3 cbz cbr",
                                       web: "html htm css scss sass less",
                                       code: "js ts jsx tsx qml py c cpp cc cxx h hpp rs go java kt kts swift rb php lua sql vue svelte",
                                       data: "json jsonc yaml yml toml ini conf cfg xml env properties lock",
                                       executable: "sh bash zsh fish exe appimage run bat cmd ps1 desktop",
                                       disk: "iso img qcow2 vhd vhdx vdi dmg",
                                       font: "otf ttf woff woff2",
                                       zip: "zip",
                                       tar: "tar",
                                       gzip: "gz tgz",
                                       xz: "xz txz",
                                       bzip: "bz2 tbz2",
                                       zstd: "zst",
                                       sevenzip: "7z",
                                       rar: "rar",
                                       archive: "lz lzma lz4 br cab deb rpm"
                                     })
  property var _mounts: []
  FileView {
    id: mountInfo
    path: "/proc/self/mountinfo"
    printErrors: false
    onLoaded: root._mounts = root.parseMounts(text())
  }
  function refreshMounts() {
    mountInfo.reload();
  }

  Connections {
    target: FileVolumes
    function onVolumesChanged() {
      root.refreshMounts();
    }
  }

  function fileType(name) {
    var lower = name.toLowerCase();
    if ([".env", ".gitconfig", ".editorconfig"].includes(lower))
      return "data";
    if (["makefile", "dockerfile", "cmakelists.txt"].includes(lower))
      return "code";
    if (["readme", "license", "changelog"].includes(lower))
      return "text";
    var ext = extension(name);
    for (var type of Object.keys(extensions))
      if (extensions[type].split(" ").includes(ext))
        return type;
    return "unknown";
  }
  function group(type) {
    for (var key of Object.keys(groups))
      if (groups[key].includes(type))
        return key;
    return "rest";
  }
  function isHidden(name) {
    return name.startsWith(".");
  }
  function parseMounts(text) {
    return text.split("\n").filter(line => line.includes(" - ")).map(line => {
      var halves = line.split(" - "), fields = halves[0].split(" ");
      var path = fields[4].replace(/\\([0-7]{3})/g, (_, octal) => String.fromCharCode(parseInt(octal, 8)));
      var fs = halves[1].split(" ")[0];
      return {
        path: path,
        network: /^(cifs|smb3?|nfs4?|sshfs|sftp|davfs2?|webdav|fuse\.(sshfs|rclone|gvfsd-fuse))$/.test(fs)
      };
    });
  }
  function folderKind(path, mounts, xdg) {
    mounts = mounts === undefined ? _mounts : mounts;
    xdg = xdg === undefined ? FilePlaces.xdgFolders : xdg;
    path = path.length > 1 ? path.replace(/\/+$/, "") : path;
    var covering = null;
    for (var mount of mounts)
      if ((path === mount.path || path.startsWith(mount.path === "/" ? "/" : mount.path + "/")) && (!covering || mount.path.length > covering.path.length))
        covering = mount;
    if (covering && covering.network)
      return "network";
    for (var key of Object.keys(xdg))
      if (path === xdg[key])
        return key.toLowerCase();
    return "ordinary";
  }
  function artwork(name, directory, path) {
    var type = directory ? "folder" : fileType(name);
    return {
      type: type,
      group: directory ? "folder" : group(type),
      folder: directory ? folderKind(path) : "",
      hidden: isHidden(name)
    };
  }
  property var _iconColors: ({})
  onFolderRoleChanged: clearIconColors()
  onNetworkRoleChanged: clearIconColors()
  onMediaRoleChanged: clearIconColors()
  onTextRoleChanged: clearIconColors()
  onRestRoleChanged: clearIconColors()
  onArchiveRoleChanged: clearIconColors()
  function clearIconColors() {
    _iconColors = {};
  }
  function iconColors(descriptor) {
    var role = descriptor.type === "folder" ? (descriptor.folder === "network" ? networkRole : folderRole) : ({
                                                                                                                media: mediaRole,
                                                                                                                text: textRole,
                                                                                                                rest: restRole,
                                                                                                                archives: archiveRole
                                                                                                              })[descriptor.group];
    var types = groups[descriptor.group] || ["folder"];
    var key = [role.r, role.g, role.b, role.a, descriptor.type, descriptor.group].join(":");
    if (!_iconColors[key])
      _iconColors[key] = IconColors.palette(role, Math.max(0, types.indexOf(descriptor.type)), types.length);
    return _iconColors[key];
  }

  // The data folders of this installation, which are not always under /usr.
  function mimeFolders() {
    var folders = [];
    for (var url of Array.from(Core.StandardPaths.standardLocations(Core.StandardPaths.GenericDataLocation))) {
      var folder = PortalPaths.qmlUrlToPath(String(url));
      if (folder.ok && !folders.includes(folder.path))
        folders.push(folder.path);
    }
    return folders;
  }

  function loadMime() {
    var folders = mimeFolders();
    var load = {
      pending: folders.length * MimeData.tables.length,
      roots: []
    };
    _mimeLoad = load;
    for (var folder of folders) {
      var tables = {};
      load.roots.push(tables);
      for (var table of MimeData.tables)
        _readMime(load, tables, table, folder + "/mime/" + table);
    }
  }

  // load stays in this closure: an object handed over as an initial property
  // arrives as a copy, and every file would count down its own.
  function _readMime(load, tables, table, path) {
    var file = mimeFile.createObject(root, {
                                       path: path
                                     });
    file.settled.connect(text => {
      tables[table] = text;
      file.destroy();
      root._mimeRead(load);
    });
  }

  function _mimeRead(load) {
    if (--load.pending > 0 || load !== _mimeLoad)
      return;
    var next = MimeData.merge(load.roots);
    if (next.globs.length > 0)
      _mime = next;
    else
      Logger.w("FileTypes", "No shared MIME data was found");
    _mimeLoad = null;
    filtersChanged();
  }

  Component.onCompleted: loadMime()
  Component {
    id: mimeFile
    FileView {
      signal settled(string text)
      printErrors: false
      onLoaded: settled(text())
      onLoadFailed: settled("")
    }
  }

  function extension(name) {
    var dot = name.lastIndexOf(".");
    return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
  }

  function previewKind(name) {
    var ext = extension(name);
    // Retain the legacy kind spelling for callers, not as a decoder choice.
    if (["gif", "webp"].includes(ext))
      return "animatedImage";
    if (ImageTypes.recognizes(ext))
      return "image";
    if (["mp4", "mkv", "webm", "mov", "avi", "m4v", "mpeg"].includes(ext))
      return "video";
    if (["mp3", "flac", "wav", "ogg", "opus", "m4a", "aac"].includes(ext))
      return "audio";
    if (ext === "pdf")
      return "pdf";
    if (["txt", "md", "log", "json", "js", "ts", "qml", "py", "sh", "c", "cpp", "h", "rs", "html", "css", "xml", "yaml", "yml", "toml", "ini", "conf", "csv"].includes(ext) || ["Makefile", "LICENSE", "README"].includes(name))
      return "text";
    return "none";
  }

  function icon(name, directory) {
    if (directory)
      return "filepicker-folder";
    var kind = previewKind(name);
    return ({
              image: "filepicker-photo",
              animatedImage: "filepicker-photo",
              video: "filepicker-video",
              audio: "filepicker-music",
              text: "filepicker-file-text",
              pdf: "filepicker-text"
            })[kind] || "filepicker-file";
  }

  function matchesGlob(name, pattern, sensitive) {
    return MimeData.matchesGlob(name, pattern, sensitive);
  }

  function matchesFilter(name, filter) {
    if (!filter || !filter[1] || filter[1].length === 0)
      return true;
    for (var rule of filter[1]) {
      if (rule[0] === 0 && matchesGlob(name, rule[1], true))
        return true;
      if (rule[0] === 1) {
        for (var entry of _mime.globs) {
          if (MimeData.matchesMime(_mime, entry.mime, rule[1], []) && matchesGlob(name, entry.pattern, entry.sensitive))
            return true;
        }
      }
    }
    return false;
  }

  function saveSuffixes(filter) {
    return SaveNames.suffixes(filter, _mime.globs, _mime.aliases);
  }

  function formatSize(bytes, locale) {
    if (bytes === undefined || !Number.isFinite(bytes))
      return "";
    var size = Math.max(0, bytes);
    var unit = size < 1024 ? 0 : Math.min(4, Math.floor(Math.log(size) / Math.log(1024)));
    // QML's Number.toLocaleString defaults to two decimal places, unlike the
    // browser API. Precision belongs here, not in a pre-rounded intermediate.
    return (size / Math.pow(1024, unit)).toLocaleString(locale || Qt.locale(), "f", unit === 0 ? 0 : 1) + " " + ["B", "KiB", "MiB", "GiB", "TiB"][unit];
  }

  function formatDate(value, locale) {
    var date = new Date(value);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleString(locale || Qt.locale(), Locale.ShortFormat);
  }
}
