pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/SoundRequests.js" as Requests
import qs.Commons

Singleton {
  id: root

  readonly property var _requests: Requests.create()
  property Component _playerComponent: null

  // Check if QtMultimedia is available
  property bool multimediaAvailable: false

  // Container for dynamically created players
  Item {
    id: playersContainer
  }

  Component.onCompleted: {
    // Test if QtMultimedia is available by trying to create a simple component
    try {
      var testComponent = Qt.createQmlObject(`
        import QtQuick
        import QtMultimedia
        Item {}
      `, root, "MultimediaTest");
      if (testComponent) {
        multimediaAvailable = true;
        testComponent.destroy();
        Logger.i("SoundService", "QtMultimedia found - sound playback enabled");
      }
    } catch (e) {
      multimediaAvailable = false;
      Logger.w("SoundService", "QtMultimedia not available - no audio will be played from the shell");
    }
  }

  function resolvePath(soundPath) {
    if (!soundPath || soundPath === "") {
      return "";
    }

    let resolvedPath = soundPath;

    // If it's just a filename (no path separators), assume it's in Assets/Sounds/
    if (!soundPath.includes("/") && !soundPath.startsWith("file://")) {
      resolvedPath = Quickshell.shellDir + "/Assets/Sounds/" + soundPath;
    } else if (!soundPath.startsWith("/") && !soundPath.startsWith("file://")) {
      // Relative path - assume it's relative to shellDir
      resolvedPath = Quickshell.shellDir + "/" + soundPath;
    } else if (soundPath.startsWith("file://")) {
      resolvedPath = soundPath.substring(7); // Remove "file://" prefix
    }
    // Absolute paths are used as-is

    return resolvedPath;
  }

  // Returns a handle for stopPlayback(), or 0 if nothing will play. The option
  // `ended` is called once when the sound finishes, fails or is stopped.
  function playSound(soundPath, options) {
    if (!soundPath || soundPath === "") {
      Logger.w("SoundService", "No sound path provided");
      return 0;
    }

    if (!multimediaAvailable) {
      Logger.d("SoundService", "QtMultimedia not available, cannot play sound:", soundPath);
      return 0;
    }

    const opts = options || {};
    const resolvedPath = resolvePath(soundPath);
    const repeat = opts.repeat ?? false;

    // A repeating sound replaces an earlier repeat of the same file only.
    if (repeat)
      Requests.matching(_requests, resolvedPath, true).forEach(request => _end(request));

    const request = Requests.add(_requests, resolvedPath, {
                                   "url": soundPath.startsWith("file://") ? soundPath : Requests.fileUrl(resolvedPath),
                                   "volume": Math.max(0, Math.min(1, opts.volume ?? 1.0)),
                                   "repeat": repeat,
                                   "ended": opts.ended,
                                   "fallback": opts.fallback ? Quickshell.shellDir + "/Assets/Sounds/notification.mp3" : ""
                                 });
    _start(request);
    return Requests.find(_requests, request.id) ? request.id : 0;
  }

  function _createPlayer(request) {
    if (!_playerComponent)
      _playerComponent = Qt.createComponent("SoundPlayer.qml");
    const player = _playerComponent.createObject(playersContainer, {
                                                   "sound": request.url,
                                                   "repeat": request.repeat,
                                                   "volume": request.volume
                                                 });
    if (!player)
      Logger.w("SoundService", "Failed to create MediaPlayer:", _playerComponent.errorString());
    return player;
  }

  function _start(request) {
    const attempt = ++request.attempt;
    const player = _createPlayer(request);
    if (!player) {
      _fail(request, attempt, "no player");
      return;
    }
    request.player = player;
    player.failed.connect(error => _fail(request, attempt, error));
    player.ended.connect(() => {
      if (Requests.isCurrent(_requests, request, attempt))
        _end(request);
    });
    Logger.d("SoundService", "Playing sound:", request.url, `(volume: ${Math.round(request.volume * 100)}%)`, request.repeat ? "(repeat)" : "");
    player.begin();
  }

  function _fail(request, attempt, error) {
    if (!Requests.isCurrent(_requests, request, attempt))
      return;
    Logger.w("SoundService", "Error playing sound:", request.url, error);
    if (Requests.useFallback(request)) {
      _retire(request);
      _start(request);
    } else {
      _end(request);
    }
  }

  // Forget the player before stopping it, because stopping it emits signals.
  function _retire(request) {
    const player = request.player;
    request.player = null;
    request.attempt++;
    if (player) {
      player.stop();
      player.destroy();
    }
  }

  function _end(request) {
    if (!Requests.remove(_requests, request))
      return;
    _retire(request);
    request.ended?.();
  }

  // Stops the one sound that playSound() returned this handle for.
  function stopPlayback(handle) {
    const request = Requests.find(_requests, handle);
    if (request)
      _end(request);
  }

  // Stops every sound playing this file, or every sound without a path.
  function stopSound(soundPath) {
    const path = soundPath ? resolvePath(soundPath) : "";
    Requests.matching(_requests, path, false).forEach(request => _end(request));
    Logger.d("SoundService", soundPath ? "Stopped sound: " + path : "Stopped all sounds");
  }
}
