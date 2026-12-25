import QtQuick
import QtQuick.Window
import Quickshell
import Quickshell.Services.Mpris
import qs.Commons
import qs.Modules.LockScreen
import qs.Services.Media

// The real lock screen panel, without locking anything. What it shows and what
// is read for it have to agree at every step.
ShellRoot {
  id: root
  // The panel finds this in the lock screen around it.
  property var lockContext: null

  QtObject {
    id: player
    readonly property string identity: "Player"
    readonly property string dbusName: "org.mpris.MediaPlayer2.Player"
    readonly property int uniqueId: 1
    readonly property string desktopEntry: identity
    readonly property string trackTitle: "Song"
    readonly property string trackArtUrl: ""
    readonly property string trackArtist: ""
    readonly property string trackAlbum: ""
    readonly property var metadata: ({})
    readonly property int playbackState: MprisPlaybackState.Playing
    readonly property bool isPlaying: true
    readonly property bool canPlay: true
    readonly property bool canPause: true
    readonly property bool canControl: true
    readonly property bool canGoNext: true
    readonly property bool canGoPrevious: true
    readonly property bool canSeek: true
    readonly property real position: 4
    readonly property real length: 100
  }

  Window {
    id: window
    width: 1280
    height: 720
    visible: true

    TextInput {
      id: password
    }
    Loader {
      id: panel
      anchors.fill: parent
      active: false
      sourceComponent: LockScreenPanel {
        passwordInput: password
        lockControl: null
        batteryIndicator: QtObject {
          readonly property bool isReady: false
          readonly property real percent: 0
          readonly property bool charging: false
          readonly property string icon: ""
        }
        keyboardLayout: QtObject {
          readonly property string currentLayout: "Unknown"
        }
      }
    }

    SharedControlSteps {
      // Every spectrum widget has these two properties; nothing else has both.
      function barsShown() {
        return all(panel, item => item.visible && item.fillColor !== undefined && item.mirrored !== undefined).length > 0;
      }
      function reads() {
        return SpectrumService._shouldRun;
      }
      function both() {
        return barsShown() && reads();
      }
      function neither() {
        return !barsShown() && !reads();
      }
      function offer(players) {
        FixturePlayers.players.values = players;
      }

      Component.onCompleted: run([
                                   {
                                     name: "without a player there are no bars and nothing is read",
                                     act: () => {
                                       Settings.data.audio.visualizerType = "linear";
                                       panel.active = true;
                                     },
                                     settle: 4,
                                     until: () => panel.item && neither()
                                   },
                                   same("the media buttons are off by default", () => Settings.data.general.enableLockScreenMediaControls, false),
                                   {
                                     name: "the bars of a player are read with default settings",
                                     act: () => offer([player]),
                                     until: both
                                   },
                                   {
                                     name: "the media buttons do not change that",
                                     act: () => Settings.data.general.enableLockScreenMediaControls = true,
                                     settle: 4,
                                     until: both
                                   },
                                   {
                                     name: "nothing is read once the player is gone",
                                     act: () => offer([]),
                                     until: neither
                                   },
                                   {
                                     name: "every kind of bars is read",
                                     act: () => {
                                       offer([player]);
                                       Settings.data.audio.visualizerType = "wave";
                                     },
                                     until: both
                                   },
                                   {
                                     name: "mirrored bars too",
                                     act: () => Settings.data.audio.visualizerType = "mirrored",
                                     until: both
                                   },
                                   {
                                     name: "nothing is read without a visualizer",
                                     act: () => Settings.data.audio.visualizerType = "none",
                                     until: neither
                                   },
                                   {
                                     name: "nothing is read for the compact lock screen",
                                     act: () => {
                                       Settings.data.audio.visualizerType = "linear";
                                       Settings.data.general.compactLockScreen = true;
                                     },
                                     settle: 4,
                                     until: neither
                                   },
                                   {
                                     name: "the full lock screen reads again",
                                     act: () => Settings.data.general.compactLockScreen = false,
                                     until: both
                                   },
                                   {
                                     name: "nothing is read once the lock screen is gone",
                                     act: () => panel.active = false,
                                     until: () => panel.item === null && !reads()
                                   }
                                 ])
    }
  }
}
