import QtQuick
import Quickshell
import Quickshell.Io
import "../../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.Files

ShellRoot {
  id: root
  property var results: ({})
  property var current: null
  property var owner: null
  property int completed: 0
  property int pending: 0
  property int failures: 0
  property var streamed: []
  property string lastOperation: ""

  Component {
    id: ownerFactory
    QtObject {}
  }
  Component {
    id: builtFactory
    Process {
      stdout: StdioCollector {}
    }
  }

  function record(name, result) {
    var next = Object.assign({}, results);
    next[name] = {
      calls: (next[name] ? next[name].calls : 0) + 1,
      result: result
    };
    results = next;
    current = null;
  }

  // open() reports each line while the worker runs, and its end apart from them.
  function openStream(parent, name, argv, ended) {
    root.streamed = [];
    root.current = OwnedProcess.open(parent, argv, function (line) {
      root.streamed = root.streamed.concat([line]);
    }, function (error) {
      root.record(name, {
                    error: error,
                    lines: root.streamed
                  });
      if (ended)
        ended();
    });
  }

  function nextChild() {
    if (pending === 0)
      return;
    OwnedProcess.run(root, ["/usr/bin/true"], null, function (result) {
      if (!result.success)
        ++root.failures;
      --root.pending;
      ++root.completed;
      Qt.callLater(root.nextChild);
    });
  }

  IpcHandler {
    target: "ownedProcessTest"
    function state(): string {
      return JSON.stringify({
                              results: root.results,
                              completed: root.completed,
                              pending: root.pending,
                              failures: root.failures,
                              streamed: root.streamed,
                              lastOperation: root.lastOperation,
                              childPid: root.current ? root.current.processId : 0,
                              childRunning: root.current ? root.current.running : false,
                              pid: Quickshell.processId
                            });
    }
    function start(encoded: string): void {
      var request = JSON.parse(decodeURIComponent(encoded));
      root.lastOperation = "start:" + request.name;
      root.current = OwnedProcess.run(root, request.argv, request.input, function (result) {
        root.record(request.name, result);
      });
    }
    function status(argv: string): void {
      OwnedProcess.runStatus(root, JSON.parse(decodeURIComponent(argv)), function (result) {
        root.record("status", result);
      });
    }
    function built(name: string, argv: string): void {
      OwnedProcess.runBuilt(function () {
        const command = JSON.parse(decodeURIComponent(argv));
        return command ? builtFactory.createObject(root, {
                                                     command: command
                                                   }) : null;
      }, function (result) {
        root.record(name, result);
      });
    }
    function stream(name: string, argv: string): void {
      root.openStream(root, name, JSON.parse(decodeURIComponent(argv)));
    }
    function streamChain(argv: string): void {
      const command = JSON.parse(decodeURIComponent(argv));
      root.openStream(root, "stream-first", command, function () {
        root.openStream(root, "stream-second", command);
      });
    }
    function ownedStream(argv: string): void {
      root.owner = ownerFactory.createObject(root);
      root.openStream(root.owner, "stream-owner", JSON.parse(decodeURIComponent(argv)));
    }
    function write(text: string): void {
      root.current.write(JSON.parse(decodeURIComponent(text)));
    }
    function closeInput(): void {
      root.current.stdinEnabled = false;
    }
    function stop(): void {
      root.current.running = false;
    }
    function kill(): void {
      root.current.signal(9);
    }
    function owned(argv: string): void {
      root.owner = ownerFactory.createObject(root);
      root.current = OwnedProcess.run(root.owner, JSON.parse(decodeURIComponent(argv)), null, function (result) {
        root.record("owner", result);
      });
    }
    function destroyOwner(): void {
      root.current = null;
      root.owner.destroy();
      root.owner = null;
    }
    function chain(argv: string): void {
      OwnedProcess.run(root, JSON.parse(decodeURIComponent(argv)), null, function (first) {
        root.record("chain-first", first);
        OwnedProcess.run(root, JSON.parse(decodeURIComponent(argv)), null, function (second) {
          root.record("chain-second", second);
        });
      });
    }
    function batch(count: int): void {
      root.pending = count;
      root.nextChild();
    }
    function collect(): void {
      gc();
    }
    function quit(): void {
      Qt.quit();
    }
  }
}
