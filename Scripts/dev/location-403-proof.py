#!/usr/bin/env python3
"""Drive the actual LocationService against a guest-only HTTP 403 fixture."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import threading
from urllib.parse import parse_qs, urlsplit

from fixture_profile import without_shell_overrides


def write(root, name, contents):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    root = args.work.resolve()
    root.mkdir()
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            endpoint = urlsplit(self.path)
            requests.append((endpoint.path, parse_qs(endpoint.query)['q'][0]))
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b'fixture forbidden')

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            src = args.source.resolve()
            qml = (src / 'Services/Location/LocationService.qml').read_text()
            endpoint = 'https://nominatim.openstreetmap.org'
            assert qml.count(endpoint) == 1
            write(root, 'Services/Location/LocationService.qml', qml.replace(endpoint, f'http://127.0.0.1:{server.server_port}'))
            write(root, 'Services/Location/qmldir', 'singleton LocationService 1.0 LocationService.qml\n')
            for helper in src.glob('Helpers/Location*.js'):
                write(root, f'Helpers/{helper.name}', helper.read_text())
            write(root, 'qs/Commons/qmldir', '\n'.join(f'singleton {name} 1.0 {name}.qml' for name in ('Settings', 'Time', 'Logger')) + '\n')
            write(root, 'qs/Commons/Settings.qml', '''pragma Singleton
import QtQuick
QtObject {
  property string cacheDir: ""
  property bool isLoaded: true
  property bool readOnly: false
  property QtObject data: QtObject {
    property QtObject location: QtObject {
      property string name: "first"
      property bool autoLocate: false
      property bool weatherEnabled: false
      property bool weatherTaliaMascotAlways: false
    }
    property QtObject colorSchemes: QtObject { property string schedulingMode: "off" }
  }
}
''')
            write(root, 'qs/Commons/Time.qml', '''pragma Singleton
import QtQuick
QtObject { property double timestamp: 1000; property date now: new Date() }
''')
            write(root, 'qs/Commons/Logger.qml', '''pragma Singleton
import QtQuick
QtObject {
  function i(...args) {}
  function d(...args) {}
  function w(...args) { console.log(args.join(" ")); }
}
''')
            write(root, 'shell.qml', '''import QtQuick
import Quickshell
import qs.Commons
import "Services/Location"
ShellRoot {
  Component.onCompleted: LocationService.init()
  Timer {
    property int ticks: 0
    interval: 250
    running: true
    repeat: true
    onTriggered: {
      ticks++;
      Time.timestamp += 20;
      if (ticks === 8)
        Settings.data.location.name = "second";
      if (ticks === 16) {
        Qt.quit();
      } else {
        LocationService.update();
      }
    }
  }
}
''')
            with (root / 'shell.log').open('w') as log:
                subprocess.run(['qs', '-n', '-p', str(root / 'shell.qml')], env=dict(without_shell_overrides(),
                    QML_IMPORT_PATH=str(root), QT_QPA_PLATFORM='offscreen',
                    ATMOSPHERA_WEATHER_FILE=str(root / 'location.json')),
                    stdout=log, stderr=subprocess.STDOUT, check=True, timeout=20)
        finally:
            server.shutdown()
            thread.join(timeout=5)
    print(requests)
    assert requests == [('/search', 'first'), ('/search', 'second')], requests
    print('PASS: one HTTP 403 per location; subsequent updates did not retry')


if __name__ == '__main__':
    main()
