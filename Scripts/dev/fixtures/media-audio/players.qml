import QtQuick
import QtQuick.Window
import QtTest
import Quickshell
import Quickshell.Services.Mpris
import qs.Commons
import qs.Modules.Cards
import qs.Services.Media

ShellRoot {
  id: root
  // MediaCard finds its output by this name.
  readonly property var screen: Quickshell.screens[0] ?? null

  component Player: QtObject {
    required property string identity
    readonly property string dbusName: "org.mpris.MediaPlayer2." + identity
    property int uniqueId: 1
    property string desktopEntry: identity
    property string trackTitle: identity + " song"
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
    property real length: 100
    function nextTrack() {
      uniqueId++;
      position = 0;
      metadata = {
        title: "track " + uniqueId
      };
    }
  }
  Player {
    id: first
    identity: "First"
  }
  Player {
    id: second
    identity: "Second"
    position: 30
  }
  Player {
    id: third
    identity: "Third"
    position: 50
  }

  Window {
    width: 500
    height: 420
    visible: true
    MediaCard {
      id: card
      width: 460
      height: 380
    }
    TestEvent {
      id: pointer
    }
    SharedControlSteps {
      id: steps
      // What the media panel's own player list does in each source.
      function pick(player) {
        if (MediaService.selectPlayer)
          MediaService.selectPlayer(player);
        else
          MediaService.currentPlayer = player;
      }
      function offer(players) {
        FixturePlayers.players.values = players;
      }
      function slider() {
        return one(card, item => item.snapMode !== undefined && item.heightRatio !== undefined);
      }
      // The context menu is a popup, so it is not among the visual children.
      function menuOf(item) {
        for (let i = 0; i < item.data.length; i++) {
          if (item.data[i]?.openAtItem !== undefined)
            return item.data[i];
        }
        return null;
      }
      function menu() {
        return menuOf(one(card, item => menuOf(item) !== null));
      }
      // The selector's own click handler fills the menu.
      function openMenu() {
        one(card, item => item.visible && item.cursorShape === Qt.PointingHandCursor && item.width > 300).clicked(null);
        return menu().model.map(row => row.label);
      }
      function press(ratio) {
        const item = slider();
        pointer.mousePress(item, item.width * ratio, item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
      }
      function drag(ratio) {
        const item = slider();
        pointer.mouseMove(item, item.width * ratio, item.height / 2, 0, Qt.LeftButton, Qt.NoModifier);
      }
      function release(ratio) {
        const item = slider();
        pointer.mouseRelease(item, item.width * ratio, item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
      }
      function start(position) {
        offer([first, second, third]);
        pick(first);
        first.position = position;
      }

      Component.onCompleted: run([
                                   {
                                     name: "the card shows the first player",
                                     act: () => offer([first, second, third]),
                                     until: () => MediaService.playerIdentity === "First" && slider().visible && slider().width > 0
                                   },
                                   same("a paused player that is picked shows its own position", () => {
                                     pick(second);
                                     return [MediaService.playerIdentity, MediaService.currentPosition, MediaService.selectedPlayerIndex];
                                   }, ["Second", 30, 1]), same("and stays picked when another player reports something", () => {
                                     first.metadata = {
                                       title: "late artwork"
                                     };
                                     return MediaService.playerIdentity;
                                   }, "Second"), same("and when a player before it goes away", () => {
                                     offer([second, third]);
                                     return [MediaService.playerIdentity, MediaService.selectedPlayerIndex];
                                   }, ["Second", 0]), same("a menu row means the player it named", () => {
                                     offer([first, second, third]);
                                     pick(first);
                                     const rows = openMenu(), popup = menu();
                                     offer([first, third]);
                                     offer([third, second, first]);
                                     popup.triggered("1");
                                     const kept = MediaService.playerIdentity;
                                     popup.triggered("2");
                                     popup.close();
                                     return [rows, kept, MediaService.playerIdentity];
                                   }, [["First", "Second", "Third"], "Second", "Third"]), same("a row whose player is gone chooses nobody", () => {
                                     offer([first, second, third]);
                                     pick(first);
                                     openMenu();
                                     const popup = menu();
                                     offer([first, third]);
                                     popup.triggered("1");
                                     popup.close();
                                     return MediaService.playerIdentity;
                                   }, "First"),
                                   {
                                     name: "a drag seeks the player it was made on",
                                     act: () => {
                                       start(4);
                                       press(0.3);
                                       drag(0.8);
                                       release(0.8);
                                     },
                                     until: () => first.position > 60 && !MediaService.isSeeking
                                   },
                                   {
                                     name: "picking another player ends the drag",
                                     act: () => {
                                       start(4);
                                       press(0.1);
                                       drag(0.8);
                                       pick(second);
                                       release(0.8);
                                     },
                                     settle: 6,
                                     until: () => second.position === 30 && MediaService.currentPosition === 30 && !MediaService.isSeeking
                                   },
                                   {
                                     name: "and so does the next track",
                                     act: () => {
                                       start(4);
                                       press(0.1);
                                       drag(0.8);
                                       first.nextTrack();
                                       release(0.8);
                                     },
                                     settle: 6,
                                     until: () => first.position === 0 && !MediaService.isSeeking && slider().visualPosition < 0.05
                                   },
                                   {
                                     name: "the next drag works again",
                                     act: () => {
                                       press(0.1);
                                       drag(0.7);
                                       release(0.7);
                                     },
                                     until: () => first.position > 50
                                   },
                                   same("a card that goes away leaves no seek behind", () => {
                                     start(4);
                                     press(0.3);
                                     const during = MediaService.isSeeking;
                                     card.visible = false;
                                     return [during, MediaService.isSeeking];
                                   }, [true, false])])
    }
  }
}
