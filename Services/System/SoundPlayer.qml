import QtMultimedia
import QtQuick

// One playback. SoundService loads this file only when QtMultimedia exists.
MediaPlayer {
  id: player

  required property url sound
  required property bool repeat
  required property real volume

  signal ended
  signal failed(string error)

  // Loading may fail at once, so it waits until the owner listens.
  function begin(): void {
    source = sound;
    play();
  }

  loops: repeat ? MediaPlayer.Infinite : 1
  audioOutput: AudioOutput {
    volume: player.volume
  }
  onErrorOccurred: (error, errorString) => failed(errorString)
  onMediaStatusChanged: {
    if (mediaStatus === MediaPlayer.EndOfMedia)
      ended();
  }
}
