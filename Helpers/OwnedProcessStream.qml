import QtQuick
import Quickshell.Io

Process {
  id: root

  signal received(string line)

  stdinEnabled: true

  stdout: SplitParser {
    onRead: line => root.received(line)
  }
}
