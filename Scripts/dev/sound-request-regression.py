#!/usr/bin/env python3
"""Sounds and the timer alarm, over a controlled QtMultimedia module."""
import json
import unittest

from service_fixture import ROOT, probe, service_fixture, singleton


MODULE = {
    'qmldir': 'module QtMultimedia\nsingleton Registry 1.0 Registry.qml\nMediaPlayer 1.0 MediaPlayer.qml\nAudioOutput 1.0 AudioOutput.qml\n',
    'Registry.qml': singleton('property var players: []\nproperty string broken: ""'),
    'AudioOutput.qml': 'import QtQuick\nQtObject { property real volume }\n',
    'MediaPlayer.qml': '''import QtQuick
QtObject {
  id: player
  enum Loops { Once = 1, Infinite = 99 }
  enum PlaybackState { StoppedState, PlayingState }
  enum MediaStatus { NoMedia, EndOfMedia }
  property url source
  property int loops: 1
  property var audioOutput
  property int playbackState: MediaPlayer.StoppedState
  property int mediaStatus: MediaPlayer.NoMedia
  signal errorOccurred(int error, string errorString)
  function play() {
    Registry.players.push(player);
    if (Registry.broken !== "" && String(source).includes(Registry.broken))
      errorOccurred(1, "controlled failure");
    else
      playbackState = MediaPlayer.PlayingState;
  }
  function stop() { playbackState = MediaPlayer.StoppedState; }
  function finish() {
    mediaStatus = MediaPlayer.EndOfMedia;
    playbackState = MediaPlayer.StoppedState;
  }
}
''',
}
PROBE = probe('''
    function play(path: string, options: string): int {
      const handle = SoundService.playSound(path, Object.assign(JSON.parse(options), {"ended": () => probe.ended++}));
      return handle || 0;
    }
    function stop(path: string): void { SoundService.stopSound(path); }
    function stopHandle(handle: int): void { SoundService.stopPlayback(handle); }
    function finish(index: int): void { Registry.players[index].finish(); }
    function fail(index: int): void { Registry.players[index].errorOccurred(1, "controlled failure"); }
    function breaks(part: string): void { Registry.broken = part; }
    function alarm(): void { Time.timerOnFinished(); }
    function pause(): void { Time.timerPause(); }
    function state(): string {
      return JSON.stringify({
        "ready": SoundService.multimediaAvailable,
        "ended": probe.ended,
        "alarm": Time.timerSoundPlaying,
        "playing": probe.playing()
      });
    }
''', 'import QtMultimedia\nimport qs.Commons\nimport qs.Services.System', '''
  property int ended: 0
  // Player numbers in the order they were started.
  function playing() {
    return Registry.players.map((player, index) => player && player.playbackState === MediaPlayer.PlayingState ? index : -1).filter(index => index >= 0);
  }
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const sounds = Requests.create();
      const add = (path, repeat, fallback) => Requests.add(sounds, path, {"url": Requests.fileUrl(path), "volume": 1, "repeat": repeat, "fallback": fallback});
      const loop = add("/a", true, "/b");
      const shot = add("/a", false, "/b");
      same("own identity", loop.id === shot.id, false);
      same("a repeat has no fallback", Requests.useFallback(loop), false);
      same("the fallback is used once", [Requests.useFallback(shot), shot.url, Requests.useFallback(shot)], [true, "file:///b", false]);
      same("no fallback to itself", Requests.useFallback(add("/b", false, "/b")), false);
      same("repeats of a path", Requests.matching(sounds, "/a", true).map(r => r.id), [loop.id]);
      same("all of a path", Requests.matching(sounds, "/a", false).length, 2);
      same("everything", Requests.matching(sounds, "", false).length, 3);
      shot.attempt = 2;
      same("only the current attempt counts", [Requests.isCurrent(sounds, shot, 1), Requests.isCurrent(sounds, shot, 2)], [false, true]);
      same("ends once", [Requests.remove(sounds, shot) === shot, Requests.remove(sounds, shot)], [true, null]);
      same("not current after its end", Requests.isCurrent(sounds, shot, 2), false);
      same("other requests stay", Requests.find(sounds, loop.id) === loop, true);
      same("path characters", Requests.fileUrl("/a b/50%#?.wav"), "file:///a%20b/50%25%23%3F.wav");
      return JSON.stringify(failures);
    }
''', 'import "Helpers/SoundRequests.js" as Requests')
LOOP = json.dumps({'repeat': True})
ONCE = json.dumps({})
FALLBACK = json.dumps({'fallback': True})


class SoundRequests(unittest.TestCase):
    def fixture(self):
        context = service_fixture('sound')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        for name, text in MODULE.items():
            path = fixture.work / 'modules/QtMultimedia' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return fixture

    def started(self):
        fixture = self.fixture()
        fixture.copy('Services/System/SoundService.qml', 'Commons/Time.qml')
        if (ROOT / 'Services/System/SoundPlayer.qml').exists():
            fixture.copy('Services/System/SoundPlayer.qml')
        fixture.start(PROBE)
        self.assertTrue(fixture.state()['ready'])
        return fixture

    def playing(self, fixture):
        return fixture.state()['playing']

    def test_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def test_a_one_shot_does_not_take_over_the_alarm(self):
        fixture = self.started()
        fixture.call('alarm')
        fixture.call('play', 'alarm-beep.wav', ONCE)
        self.assertEqual(self.playing(fixture), [0, 1])
        fixture.call('finish', 1)
        self.assertEqual((self.playing(fixture), fixture.state()['alarm']), ([0], True))
        fixture.call('play', 'alarm-beep.wav', ONCE)
        fixture.call('pause')
        self.assertEqual((self.playing(fixture), fixture.state()['alarm']), ([2], False))

    def test_stopping_by_path_stops_every_match(self):
        fixture = self.started()
        for path, options in (('/a.wav', LOOP), ('/a.wav', ONCE), ('/b.wav', LOOP)):
            fixture.call('play', path, options)
        fixture.call('stop', '/a.wav')
        self.assertEqual((self.playing(fixture), fixture.state()['ended']), ([2], 2))
        fixture.call('stop', '')
        self.assertEqual((self.playing(fixture), fixture.state()['ended']), ([], 3))

    def test_a_repeat_replaces_only_the_repeat(self):
        fixture = self.started()
        for options in (LOOP, ONCE, LOOP):
            fixture.call('play', '/a.wav', options)
        self.assertEqual(self.playing(fixture), [1, 2])

    def test_the_fallback_keeps_the_handle(self):
        fixture = self.started()
        handle = int(fixture.call('play', '/a.wav', FALLBACK))
        fixture.call('fail', 0)
        self.assertEqual((self.playing(fixture), fixture.state()['ended']), ([1], 0))
        fixture.call('stopHandle', handle)
        self.assertEqual((self.playing(fixture), fixture.state()['ended']), ([], 1))

    def test_an_immediate_failure_ends_the_request(self):
        fixture = self.started()
        fixture.call('breaks', '.wav')
        self.assertEqual(fixture.call('play', '/a.wav', LOOP), '0')
        self.assertNotEqual(fixture.call('play', '/a.wav', FALLBACK), '0')
        fixture.call('breaks', 'file:')
        self.assertEqual(fixture.call('play', '/a.wav', FALLBACK), '0')
        self.assertEqual(fixture.state()['ended'], 2)
        fixture.call('alarm')
        self.assertFalse(fixture.state()['alarm'])


if __name__ == '__main__':
    unittest.main()
