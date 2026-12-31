import QtQuick
import Quickshell
import "FilePaths.js" as Paths

Scope {
  id: root
  property string text: ""
  property string basePath: ""
  property bool directoriesOnly: false
  property bool showHidden: false
  property var nameFilter: null
  property bool active: false
  readonly property var suggestions: _suggestions
  readonly property bool busy: _busy
  property var _suggestions: []
  property bool _busy: false
  // Inactive fields do not observe changing inputs, including a navigation
  // published while their Loader context is being invalidated. MIME loading
  // ends after FileTypes publishes its new filters.
  readonly property var _query: active ? [text, basePath, directoriesOnly, showHidden, nameFilter, FileTypes.mimeLoading] : null
  on_QueryChanged: schedule()

  function schedule() {
    worker.stop();
    _suggestions = [];
    _busy = false;
    debounce.stop();
    if (active && basePath)
      debounce.start();
  }
  function refresh() {
    var prefix = "", value = text, quoted = false;
    // Complete the current quoted name independently of previously entered
    // names. Unquoted spaces remain ordinary local filename characters.
    var start = -1;
    if (text.startsWith('"')) {
      for (var i = 0; i < text.length; i++) {
        if (text[i] === "\\" && quoted && ['"', "\\"].includes(text[i + 1])) {
          i++;
          continue;
        }
        if (text[i] === '"') {
          quoted = !quoted;
          if (quoted)
            start = i;
        }
      }
      if (quoted) {
        prefix = text.slice(0, start + 1);
        value = text.slice(start + 1).replace(/\\(["\\])/g, "$1");
      }
    }
    var uri = /^[a-z][a-z0-9+.-]*:\/\//i.test(value);
    if (uri) {
      var decoded = Paths.local(value, basePath, FilePlaces.home);
      if (!decoded.ok)
        return;
    }
    var slash = value.lastIndexOf("/");
    var head = slash >= 0 ? value.slice(0, slash + 1) : "";
    var stem = uri && !value.endsWith("/") ? Paths.leaf(decoded.path) : value.slice(slash + 1);
    if (value === "~") {
      head = "~/";
      stem = "";
    }
    var folder = Paths.local(head || basePath, basePath, FilePlaces.home);
    if (!folder.ok)
      return;
    _busy = true;
    worker.run(["-c", _listCode, JSON.stringify([folder.path, stem, showHidden, directoriesOnly])], function (result) {
      root._busy = false;
      var entries = [];
      try {
        if (result.success)
          entries = JSON.parse(result.stdout);
      } catch (error) {}
      root._suggestions = entries.filter(entry => entry.directory || FileTypes.matchesFilter(entry.name, root.nameFilter)).map(entry => ({
        name: entry.name,
        path: entry.path,
        directory: entry.directory,
        text: prefix + (uri || !Paths.isText(entry.path) ? Paths.uri(entry.path).uri : head + (quoted ? entry.name.replace(/\\/g, "\\\\").replace(/"/g, '\\"') : entry.name)) + (entry.directory ? "/" : quoted ? '"' : "")
      }));
    });
  }
  Timer {
    id: debounce
    interval: 100
    onTriggered: root.refresh()
  }
  FileWorker {
    id: worker
  }
  readonly property string _listCode: Paths.readerCode(Quickshell.shellDir, `
import json, os, sys
folder, stem, hidden, directories = json.loads(sys.argv[1])
try:
    folder = path_bytes(folder)
    with os.scandir(folder) as items:
        rows = [{'name': e.name.decode('utf-8', 'replace'), 'path': path_value(e.path), 'directory': e.is_dir()} for e in items
                if e.name.decode('utf-8', 'replace').casefold().startswith(stem.casefold()) and (hidden or stem.startswith('.') or not e.name.startswith(b'.'))
                and (not directories or e.is_dir())]
    print(json.dumps(sorted(rows, key=lambda e: (not e['directory'], e['name'].casefold()))))
except OSError:
    print('[]')
`)
}
