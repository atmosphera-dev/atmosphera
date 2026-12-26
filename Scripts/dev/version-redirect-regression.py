#!/usr/bin/env python3
"""Run in a Quickshell/Niri test VM with TMPDIR on the guest workspace disk."""
import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Lock, Thread
from time import sleep, time

from qml_probe import inject_probe, probe_owner_path
from workspace_guard import require_disk_backed_paths


RELEASE = '/repos/atmosphera-dev/atmosphera/releases/latest'
MAIN = '/repos/atmosphera-dev/atmosphera/commits/main'
QS = '/repos/quickshell-mirror/quickshell/releases/latest'
CONTRIBUTORS = '/repos/noctalia-dev/noctalia-shell/contributors?per_page=100'
SHA = 'ab' * 20
ANSWERS = {RELEASE: {'tag_name': 'v91.2.3'}, MAIN: {'sha': SHA},
           QS: {'tag_name': 'v8.7.6'}, CONTRIBUTORS: [{'login': 'redirect-fixture'}]}
CACHED = {'version': 'v90.1.2', 'qsVersion': 'v7.6.5', 'contributors': [{'login': 'cache-fixture'}]}

PROBE = r'''
  Timer {
    interval: 50; running: true; repeat: true
    property bool refreshRequested: false
    onTriggered: {
      if (!Settings.isLoaded || !Version.versionKnown || !Version.isInitialized)
        return;
      if (Quickshell.env("FIXTURE_REFRESH") === "1" && !refreshRequested) {
        refreshRequested = true;
        Version.fetchFromGitHub();
      }
      if (Version.redirectFixtureFinished < 4 * Version.redirectFixtureFetches)
        return;
      stop();
      console.log("VERSION_REDIRECT|" + JSON.stringify({release: Version.latestVersion,
        sha: Version.latestMainCommit, qs: Version.latestQSVersion,
        contributor: Version.contributors[0]?.login ?? "", unknown: I18n.tr("common.unknown"),
        fetches: Version.redirectFixtureFetches}));
      Qt.callLater(Qt.quit);
    }
  }
'''


def run(source, work, response_delay, *, refresh=False, loop=False, cache=None):
    work.mkdir()
    requests = Counter()
    request_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            with request_lock:
                requests[self.path] += 1
                first_request = requests[self.path] == 1
            if self.path in ANSWERS:
                if first_request and response_delay:
                    sleep(response_delay)
                self.send_response(301)
                self.send_header('Location', self.path if loop and self.path == RELEASE else '/moved' + self.path)
                self.end_headers()
            elif self.path.startswith('/moved') and self.path.removeprefix('/moved') in ANSWERS:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(ANSWERS[self.path.removeprefix('/moved')]).encode())
            else:
                self.send_error(404)

        def log_message(self, *args):
            pass

    shell = work / 'shell'
    shutil.copytree(source, shell, ignore=shutil.ignore_patterns('.git', '.envrc', '.qmlls.ini', '__pycache__'))
    probe = probe_owner_path(shell)
    probe.write_text(inject_probe(probe.read_text(), PROBE))
    # Instrument only the throwaway copy. Observe dispatch before a curl could
    # reach loopback, then wait for every collector of any dispatched refresh.
    version = shell / 'Services/Version.qml'
    source_text = version.read_text()
    singleton = 'Singleton {\n'
    collector = '      onStreamFinished: {\n'
    fetch = '  function fetchFromGitHub() {\n'
    counters = '  property int redirectFixtureFinished: 0\n  property int redirectFixtureFetches: 0\n'
    assert source_text.count(singleton) == source_text.count(fetch) == 1
    assert source_text.count(collector) == len(ANSWERS)
    version.write_text(source_text.replace(singleton, singleton + counters)
                       .replace(fetch, fetch + '    root.redirectFixtureFetches++;\n')
                       .replace(collector, collector + '        Qt.callLater(() => root.redirectFixtureFinished++);\n'))
    for name in ('tmp', 'home', 'config', 'data', 'cache', 'state', 'bin'):
        (work / name).mkdir()
    cache_file = work / 'cache/github.json'
    if cache == 'malformed':
        cache_file.write_text('{not json')
    elif cache is not None:
        timestamp = 1 if cache == 'expired' else int(time())
        cache_file.write_text(json.dumps(dict(CACHED, timestamp=timestamp)))
    config = work / 'config/atmosphera/settings'
    config.mkdir(parents=True)
    (config / 'general.json').write_text('{"showChangelogOnStartup":false,"autoUpdatePlugins":false}')
    bus = work / 'dbus.conf'
    bus.write_text(Path('/usr/share/dbus-1/session.conf').read_text().replace('unix:tmpdir=/tmp', f'unix:tmpdir={work}/tmp'))
    curl = work / 'bin/curl'
    # Keep the actual command's options; route only GitHub API requests to the fixture.
    curl.write_text('''#!/usr/bin/env python3
import os, sys
url = sys.argv[-1]
prefix = 'https://api.github.com'
if not url.startswith(prefix + '/'):
    sys.exit(2)
os.execv('/usr/bin/curl', ['curl', '--noproxy', '*', *sys.argv[1:-1],
                          os.environ['FIXTURE_ORIGIN'] + url.removeprefix(prefix)])
''')
    curl.chmod(0o700)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            env = dict(os.environ, HOME=str(work / 'home'), TMPDIR=str(work / 'tmp'),
                       PATH=f'{curl.parent}:{os.environ["PATH"]}', FIXTURE_ORIGIN=f'http://127.0.0.1:{server.server_port}',
                       FIXTURE_REFRESH='1' if refresh else '0',
                       QT_QPA_PLATFORM='wayland', QT_QUICK_BACKEND='software', ATMOSPHERA_DEBUG='0',
                       ATMOSPHERA_GITHUB_FILE=str(cache_file), ATMOSPHERA_UPGRADELOG_URL='http://127.0.0.1:9',
                       **{f'XDG_{name.upper()}_HOME': str(work / name) for name in ('config', 'data', 'cache', 'state')})
            result = subprocess.run(['timeout', '--kill-after=5s', '20s', 'dbus-run-session',
                                     '--config-file=' + str(bus), '--', 'qs', '--no-color', '-p', str(shell / 'shell.qml')],
                                    env=env, capture_output=True, text=True, timeout=30)
        finally:
            server.shutdown()
            thread.join()
    output = result.stdout + result.stderr
    (work / 'shell.log').write_text(output)
    assert result.returncode == 0 and 'Configuration Loaded' in output, output[-2000:]
    values = [json.loads(line.split('VERSION_REDIRECT|', 1)[1]) for line in output.splitlines() if 'VERSION_REDIRECT|' in line]
    assert len(values) == 1, (values, requests)
    value = values[0]
    print(json.dumps({'case': work.name, 'requests': dict(requests), 'version': value}), flush=True)
    fetches = value.pop('fetches')
    unknown = value.pop('unknown')
    if not refresh:
        assert not requests and fetches == 0, (requests, fetches)
        expected = {'release': unknown, 'sha': '', 'qs': unknown, 'contributor': ''}
        if cache == 'fresh':
            expected.update(release=CACHED['version'], qs=CACHED['qsVersion'], contributor=CACHED['contributors'][0]['login'])
        assert value == expected, (value, expected)
        return
    assert fetches == 1, (requests, fetches)
    for endpoint in ANSWERS:
        if loop and endpoint == RELEASE:
            assert requests[endpoint] == 4 and not requests['/moved' + endpoint], requests
        else:
            assert requests[endpoint] == requests['/moved' + endpoint] == 1, requests
    expected = {'release': 'v91.2.3', 'sha': SHA, 'qs': 'v8.7.6', 'contributor': 'redirect-fixture'}
    if loop:
        expected['release'] = unknown
    assert value == expected, (value, expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--response-delay', type=float, default=0, help='delay the first reply per API endpoint')
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    require_disk_backed_paths(source, output, os.environ['TMPDIR'])
    if output.is_relative_to(source):
        parser.error('output must be outside the source tree')
    output.mkdir()
    for cache in (None, 'expired', 'malformed', 'fresh'):
        run(source, output / f'startup-{cache or "missing"}', args.response_delay, cache=cache)
    run(source, output / 'redirect', args.response_delay, refresh=True)
    run(source, output / 'loop', args.response_delay, refresh=True, loop=True)
