import QtQuick
import Quickshell
import "FilePaths.js" as Paths

// One typed-path contract for both Name and Location. This owns asynchronous
// filesystem classification; FileRequest alone applies the resulting intent.
Scope {
  id: root
  property string basePath
  property string mode: "open"
  property bool directoryMode: false
  property bool multiple: false
  readonly property bool busy: _busy
  property bool _busy: false
  signal resolved(var result)
  signal failed(string reason)

  function invalidate() {
    worker.stop();
    _busy = false;
  }
  function resolve(text, source) {
    invalidate();
    var parsed = Paths.names(text, multiple && source === "name");
    if (!parsed.ok) {
      failed(parsed.error);
      return;
    }
    var paths = [];
    for (var value of parsed.values) {
      var path = Paths.local(value, basePath, FilePlaces.home);
      if (!path.ok) {
        failed(path.error);
        return;
      }
      paths.push(path.path);
    }
    _busy = true;
    var explicitFolder = text.includes("/") || text === "~", requiresFolder = text.endsWith("/");
    worker.run(["-c", _resolveCode, JSON.stringify(paths)], function (answer) {
      root._busy = false;
      var result;
      try {
        result = JSON.parse(answer.stdout);
      } catch (error) {
        result = null;
      }
      if (!answer.success || !result || !Array.isArray(result.directories) || !Array.isArray(result.paths))
        root.failed("selection-check-failed");
      else if (requiresFolder && !result.directories.every(value => value))
        root.failed("wrong-kind");
      else {
        var folder = paths.length === 1 && result.directories[0];
        var navigate = folder && (source === "drop" || source === "location" || (root.mode === "open" && !root.directoryMode) || (root.mode === "save" && explicitFolder));
        root.resolved({
                        action: navigate ? "navigate" : root.mode,
                        paths: result.paths,
                        source: source
                      });
      }
    });
  }
  FileWorker {
    id: worker
  }
  readonly property string _resolveCode: Paths.readerCode(Quickshell.shellDir, `
import json, os, sys
try:
    def resolve(path):
        parts = path.split(b'/')
        if not any(part in (b'.', b'..') for part in parts):
            return os.path.normpath(path)
        if os.path.isdir(path):
            return os.path.realpath(path, strict=True) if b'..' in parts else os.path.normpath(path)
        parent, leaf = os.path.split(path)
        # Check the raw parent through the kernel before canonicalizing it:
        # missing/../file and regular-file/../file are not valid paths.
        if leaf in (b'.', b'..') or not os.path.isdir(parent):
            raise OSError('unavailable parent')
        return os.path.join(os.path.realpath(parent, strict=True), leaf) if b'..' in parts else os.path.normpath(path)
    paths = [resolve(path_bytes(path)) for path in json.loads(sys.argv[1])]
    print(json.dumps({'paths': [path_value(path) for path in paths], 'directories': [os.path.isdir(path) for path in paths]}))
except (ValueError, OSError):
    print('{}')
`)
}
