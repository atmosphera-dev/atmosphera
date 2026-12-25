import Quickshell.Io

// Reads both streams and drops each chunk. A stream without a reader would be
// closed instead, and a command that still writes to it would fail.
Process {
  stdout: SplitParser {
    splitMarker: ""
  }
  stderr: SplitParser {
    splitMarker: ""
  }
}
