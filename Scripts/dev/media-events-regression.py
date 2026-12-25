#!/usr/bin/env python3
"""Exercise MediaService with a controlled Quickshell player model."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
SHELL = '''import QtQuick
import Quickshell
import Quickshell.Services.Mpris
import qs.Commons
import qs.Services.Media

Scope {
  component Player: QtObject {
    required property string identity
    readonly property string dbusName: "org.mpris.MediaPlayer2." + identity
    property string desktopEntry: identity
    property string trackTitle: ""
    property string trackArtUrl: ""
    property string trackArtist: ""
    property string trackAlbum: ""
    property var metadata: ({})
    property int playbackState: MprisPlaybackState.Paused
    readonly property bool isPlaying: playbackState === MprisPlaybackState.Playing
    property bool canPlay: true
    property bool canPause: true
    property bool canControl: true
    property bool canGoNext: true
    property bool canGoPrevious: true
    property bool canSeek: true
    property real position: 4
    property real length: 120
  }

  Player { id: first; identity: "First" }
  Player { id: second; identity: "Second" }
  Player { id: browser; identity: "Firefox" }

  function expect(actual, want, event) {
    if (actual !== want)
      throw new Error(`${event}: expected ${want}, observed ${actual}`);
  }

  function checkMediaEvents() {
    Players.players.values = [first, second];
    expect(MediaService.playerIdentity, "First", "initial selection");
    second.playbackState = MprisPlaybackState.Playing;
    expect(MediaService.playerIdentity, "Second", "another player started");
    first.playbackState = MprisPlaybackState.Playing;
    expect(MediaService.playerIdentity, "Second", "keep the playing selection");
    second.playbackState = MprisPlaybackState.Paused;
    expect(MediaService.playerIdentity, "First", "selected player paused");

    MediaService.autoSwitchingPaused = true;
    MediaService.switchToPlayer(1);
    first.metadata = {title: "A new song"};
    expect(MediaService.playerIdentity, "Second", "manual choice while auto-switch is suspended");
    Settings.data.audio.preferredPlayer = "first";
    expect(MediaService.playerIdentity, "Second", "external preference respects suspended auto-switch");
    Settings.data.audio.mprisBlacklist = ["Second"];
    expect(MediaService.playerIdentity, "First", "blacklisting a manual selection forces a replacement");
    Settings.data.audio.mprisBlacklist = [];
    MediaService.autoSwitchingPaused = false;
    expect(MediaService.playerIdentity, "First", "reconsider selection when auto-switch resumes");

    first.playbackState = MprisPlaybackState.Paused;
    Settings.data.audio.preferredPlayer = "second";
    expect(MediaService.playerIdentity, "Second", "preferred player changed");
    Settings.data.audio.mprisBlacklist = ["Second"];
    expect(MediaService.playerIdentity, "First", "selected player blacklisted");

    first.trackTitle = "Video one";
    browser.trackTitle = "Video one";
    browser.trackArtist = "Old artist";
    Players.players.values = [first, second, browser];
    expect(MediaService.trackArtist, "Old artist", "current browser pairing");
    browser.canSeek = false;
    expect(MediaService.canSeek, false, "live paired seek capability");
    browser.canPause = false;
    expect(MediaService.canPause, false, "live paired pause capability");
    browser.canGoNext = false;
    expect(MediaService.canGoNext, false, "live paired next capability");
    browser.canGoPrevious = false;
    expect(MediaService.canGoPrevious, false, "live paired previous capability");
    browser.trackArtist = "New artist";
    browser.metadata = {artist: "New artist"};
    expect(MediaService.trackArtist, "New artist", "paired player's metadata changed");
    browser.position = 9;
    expect(MediaService.currentPlayer.position, 9, "paired position reads the live player");
    Players.players.values = [browser];
    expect(MediaService.playerIdentity, "Firefox", "selected player removed");
  }

  function runTest() {
    try {
      checkMediaEvents();
      console.info("PASS media events");
      Qt.quit();
    } catch (error) {
      console.error(String(error));
      Qt.exit(1);
    }
  }
  Component.onCompleted: Qt.callLater(runTest)
}
'''


class MediaEventsTest(unittest.TestCase):
    def test_player_and_settings_events(self):
        with tempfile.TemporaryDirectory(prefix='media-') as directory:
            root = Path(directory)
            (root / 'Commons').mkdir()
            (root / 'Services/Media').mkdir(parents=True)
            (root / 'Commons/Logger.qml').write_text(
                'pragma Singleton\nimport QtQuick\nQtObject { function d(...args) {} }')
            (root / 'Commons/Settings.qml').write_text('''pragma Singleton
import QtQuick
QtObject {
  property QtObject data: QtObject {
    property QtObject audio: QtObject {
      property string preferredPlayer: ""
      property var mprisBlacklist: []
    }
  }
}
''')
            (root / 'Commons/Players.qml').write_text('''pragma Singleton
import QtQuick
QtObject { property QtObject players: QtObject { property var values: [] } }
''')
            service = (ROOT / 'Services/Media/MediaService.qml').read_text()
            (root / 'Services/Media/MediaService.qml').write_text(service.replace('Mpris.players', 'Players.players'))
            shutil.copytree(ROOT / 'Helpers', root / 'Helpers')
            (root / 'shell.qml').write_text(SHELL)
            env = dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen')
            result = subprocess.run(['qs', '--no-color', '-p', str(root / 'shell.qml')],
                                    env=env, capture_output=True, text=True, timeout=15)
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertIn('PASS media events', output)


if __name__ == '__main__':
    unittest.main()
