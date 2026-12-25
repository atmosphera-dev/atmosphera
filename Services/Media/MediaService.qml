pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Services.Mpris
import "../../Helpers/MediaSelection.js" as MediaSelection
import qs.Commons

Singleton {
  id: root

  function formatTime(seconds) {
    if (isNaN(seconds) || seconds < 0)
      return "0:00";
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var s = Math.floor(seconds % 60);
    var pad = function (n) {
      return (n < 10) ? ("0" + n) : n;
    };

    if (h > 0) {
      return h + ":" + pad(m) + ":" + pad(s);
    } else {
      return m + ":" + pad(s);
    }
  }

  property var currentPlayer: null
  property string playerIdentity: currentPlayer ? (currentPlayer.identity || "") : ""
  property real currentPosition: 0
  property bool isSeeking: false
  // The seek in progress, as returned by beginSeek().
  property var activeSeek: null
  property var _shownTarget: null
  readonly property int selectedPlayerIndex: Math.max(0, MediaSelection.indexOf(getAvailablePlayers(), currentPlayer))
  property bool isPlaying: currentPlayer ? (currentPlayer.playbackState === MprisPlaybackState.Playing || currentPlayer.isPlaying) : false
  property string trackTitle: currentPlayer ? (currentPlayer.trackTitle !== undefined ? currentPlayer.trackTitle.replace(/(\r\n|\n|\r)/g, "") : "") : ""
  property string trackArtist: currentPlayer ? (currentPlayer.trackArtist || "") : ""
  property string trackAlbum: currentPlayer ? (currentPlayer.trackAlbum || "") : ""
  property string trackArtUrl: currentPlayer ? (currentPlayer.trackArtUrl || "") : ""
  property real trackLength: currentPlayer ? ((currentPlayer.length < infiniteTrackLength) ? currentPlayer.length : 0) : 0
  property bool canPlay: currentPlayer ? currentPlayer.canPlay : false
  property bool canPause: currentPlayer ? currentPlayer.canPause : false
  property bool canGoNext: currentPlayer ? currentPlayer.canGoNext : false
  property bool canGoPrevious: currentPlayer ? currentPlayer.canGoPrevious : false
  property bool canSeek: currentPlayer ? currentPlayer.canSeek : false
  property string positionString: formatTime(currentPosition)
  property string lengthString: formatTime(trackLength)
  property real infiniteTrackLength: 922337203685

  Component.onCompleted: {
    updateCurrentPlayer();
  }

  function getAvailablePlayers() {
    if (!Mpris.players || !Mpris.players.values) {
      return [];
    }

    let allPlayers = Mpris.players.values;
    let finalPlayers = [];
    const genericBrowsers = ["firefox", "chromium", "chrome"];
    const blacklist = (Settings.data.audio && Settings.data.audio.mprisBlacklist) ? Settings.data.audio.mprisBlacklist : [];

    // Separate players into specific and generic lists
    let specificPlayers = [];
    let genericPlayers = [];
    for (var i = 0; i < allPlayers.length; i++) {
      if (!allPlayers[i])
        continue;
      const identity = String(allPlayers[i].identity || "").toLowerCase();
      const dbusName = String(allPlayers[i].dbusName || "").toLowerCase();
      const match = blacklist.find(b => {
        const s = String(b || "").toLowerCase();
        return s && (identity.includes(s) || dbusName.includes(s));
      });
      if (match)
        continue;
      if (genericBrowsers.some(b => identity.includes(b))) {
        genericPlayers.push(allPlayers[i]);
      } else {
        specificPlayers.push(allPlayers[i]);
      }
    }

    let matchedGenericIndices = {};

    // For each specific player, try to find and pair it with a generic partner
    for (var i = 0; i < specificPlayers.length; i++) {
      let specificPlayer = specificPlayers[i];
      let title1 = String(specificPlayer.trackTitle || "").trim();
      let wasMatched = false;

      if (title1) {
        for (var j = 0; j < genericPlayers.length; j++) {
          if (matchedGenericIndices[j])
            continue;
          let genericPlayer = genericPlayers[j];
          let title2 = String(genericPlayer.trackTitle || "").trim();

          if (title2 && (title1.includes(title2) || title2.includes(title1))) {
            let dataPlayer = genericPlayer;
            let identityPlayer = specificPlayer;

            let scoreSpecific = (specificPlayer.trackArtUrl ? 1 : 0);
            let scoreGeneric = (genericPlayer.trackArtUrl ? 1 : 0);
            if (scoreSpecific > scoreGeneric) {
              dataPlayer = specificPlayer;
            }

            let virtualPlayer = {
              "identity": identityPlayer.identity,
              "desktopEntry": identityPlayer.desktopEntry,
              "trackTitle": dataPlayer.trackTitle,
              "trackArtist": dataPlayer.trackArtist,
              "trackAlbum": dataPlayer.trackAlbum,
              "trackArtUrl": dataPlayer.trackArtUrl,
              "length": dataPlayer.length || 0,
              "playbackState": dataPlayer.playbackState,
              "isPlaying": dataPlayer.isPlaying || false,
              "_stateSource": dataPlayer,
              "_controlTarget": identityPlayer
            };
            Object.defineProperty(virtualPlayer, "position", {
                                    get: () => dataPlayer.position || 0
                                  });
            for (const capability of ["canPlay", "canPause", "canGoNext", "canGoPrevious", "canSeek", "canControl"])
              Object.defineProperty(virtualPlayer, capability, {
                                      get: () => dataPlayer[capability] || false
                                    });
            finalPlayers.push(virtualPlayer);
            matchedGenericIndices[j] = true;
            wasMatched = true;
            break;
          }
        }
      }
      if (!wasMatched) {
        finalPlayers.push(specificPlayer);
      }
    }

    // Add any generic players that were not matched
    for (var i = 0; i < genericPlayers.length; i++) {
      if (!matchedGenericIndices[i]) {
        finalPlayers.push(genericPlayers[i]);
      }
    }

    // Filter for controllable players
    let controllablePlayers = [];
    for (var i = 0; i < finalPlayers.length; i++) {
      let player = finalPlayers[i];
      if (player && player.canPlay) {
        controllablePlayers.push(player);
      }
    }
    return controllablePlayers;
  }

  function findActivePlayer(availablePlayers) {
    return MediaSelection.choose(availablePlayers ?? getAvailablePlayers(), currentPlayer, Settings.data.audio.preferredPlayer, MprisPlaybackState.Playing);
  }

  property bool autoSwitchingPaused: false
  onAutoSwitchingPausedChanged: {
    if (!autoSwitchingPaused)
      refreshPlayerState();
  }

  // Show the player the user picked. `player` is an entry they were offered; it
  // is refused when it is gone by now, never replaced by its neighbor.
  function selectPlayer(player): bool {
    const available = getAvailablePlayers();
    const index = MediaSelection.indexOf(available, player);
    if (index < 0)
      return false;
    publishPlayer(available[index]);
    Logger.d("Media", "Manually switched to player " + currentPlayer.identity);
    return true;
  }

  function isCurrentPlayer(player): bool {
    return player && MediaSelection.controlTarget(player) === MediaSelection.controlTarget(currentPlayer);
  }

  function switchToPlayer(index) {
    selectPlayer(getAvailablePlayers()[index]);
  }

  // Switch to the most recently active player
  function updateCurrentPlayer(availablePlayers) {
    publishPlayer(findActivePlayer(availablePlayers));
  }

  function publishPlayer(player) {
    if (player !== currentPlayer) {
      currentPlayer = player;
      Logger.d("Media", "Switching player");
    }
    retireStaleSeek();
  }

  function refreshPlayerState() {
    const available = getAvailablePlayers();
    const selected = available[MediaSelection.indexOf(available, currentPlayer)];
    // Rebuild a browser pairing even when the user's selection stays put.
    if (selected && (autoSwitchingPaused || selected.playbackState === MprisPlaybackState.Playing))
      publishPlayer(selected);
    else
      updateCurrentPlayer(available);
  }

  function playPause() {
    if (currentPlayer) {
      let stateSource = currentPlayer._stateSource || currentPlayer;
      let controlTarget = currentPlayer._controlTarget || currentPlayer;
      if (stateSource.playbackState === MprisPlaybackState.Playing) {
        controlTarget.pause();
      } else {
        controlTarget.play();
      }
    }
  }

  function play() {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canPlay) {
      target.play();
    }
  }

  function stop() {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target) {
      target.stop();
    }
  }

  function pause() {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canPause) {
      target.pause();
    }
  }

  function next() {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canGoNext) {
      target.next();
    }
  }

  function previous() {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canGoPrevious) {
      target.previous();
    }
  }

  function seek(position) {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canSeek) {
      target.position = position;
      currentPosition = position;
    }
  }

  function seekRelative(offset) {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canSeek && target.length > 0) {
      let seekPosition = target.position + offset;
      target.position = seekPosition;
      currentPosition = seekPosition;
    }
  }

  // Seek to position based on ratio (0.0 to 1.0)
  function seekByRatio(ratio) {
    let target = currentPlayer ? (currentPlayer._controlTarget || currentPlayer) : null;
    if (target && target.canSeek && target.length > 0) {
      let seekPosition = ratio * target.length;
      target.position = seekPosition;
      currentPosition = seekPosition;
    }
  }

  // A seek made with a slider belongs to the player and track it started on. When
  // either changes, the seek is over and the rest of the gesture moves nothing.
  function beginSeek() {
    if (!currentPlayer)
      return null;
    activeSeek = MediaSelection.captureTracks(currentPlayer);
    isSeeking = true;
    return activeSeek;
  }

  function moveSeek(seek, ratio): bool {
    retireStaleSeek();
    if (seek === null || seek !== activeSeek)
      return false;
    seekByRatio(ratio);
    return true;
  }

  function endSeek(seek, ratio): bool {
    if (!moveSeek(seek, ratio))
      return false;
    activeSeek = null;
    isSeeking = false;
    return true;
  }

  function cancelSeek(seek): void {
    if (seek !== null && seek === activeSeek)
      _dropSeek();
  }

  function retireStaleSeek(): void {
    if (activeSeek !== null && !MediaSelection.stillOnTracks(activeSeek, currentPlayer))
      _dropSeek();
  }

  function _dropSeek(): void {
    activeSeek = null;
    isSeeking = false;
    currentPosition = currentPlayer?.position ?? 0;
  }

  // Update progress bar every second while playing
  Timer {
    id: positionTimer
    interval: 1000
    running: currentPlayer && !root.isSeeking && currentPlayer.isPlaying && currentPlayer.length > 0 && currentPlayer.playbackState === MprisPlaybackState.Playing
    repeat: true
    onTriggered: {
      if (currentPlayer && !root.isSeeking && currentPlayer.isPlaying && currentPlayer.playbackState === MprisPlaybackState.Playing) {
        currentPosition = currentPlayer.position;
      } else {
        running = false;
      }
    }
  }

  // Avoid overwriting currentPosition while seeking due to backend position changes
  Connections {
    target: root.currentPlayer ? (root.currentPlayer._stateSource || root.currentPlayer) : null
    function onPositionChanged() {
      if (!root.isSeeking && currentPlayer) {
        currentPosition = currentPlayer.position;
      }
    }
    function onPlaybackStateChanged() {
      if (!root.isSeeking && currentPlayer) {
        currentPosition = currentPlayer.position;
      }
    }
  }

  // Position and seek follow the shown player, whoever changed it.
  onCurrentPlayerChanged: {
    const target = MediaSelection.controlTarget(currentPlayer);
    if (target !== _shownTarget) {
      _shownTarget = target;
      _dropSeek();
    } else if (!isSeeking) {
      currentPosition = currentPlayer?.position ?? 0;
    }
  }

  Instantiator {
    model: Mpris.players?.values ?? []
    delegate: Connections {
      required property var modelData
      target: modelData
      function onPlaybackStateChanged() {
        root.refreshPlayerState();
      }
      function onMetadataChanged() {
        root.refreshPlayerState();
      }
      function onCanPlayChanged() {
        root.refreshPlayerState();
      }
      function onIdentityChanged() {
        root.refreshPlayerState();
      }
    }
  }

  Connections {
    target: Settings.data.audio
    function onPreferredPlayerChanged() {
      root.refreshPlayerSettings();
    }
    function onMprisBlacklistChanged() {
      root.refreshPlayerSettings();
    }
  }

  function refreshPlayerSettings() {
    if (root.autoSwitchingPaused)
      root.refreshPlayerState();
    else
      root.updateCurrentPlayer();
  }

  // Update current player when available players change
  Connections {
    target: Mpris.players
    function onValuesChanged() {
      Logger.d("Media", "Players changed");
      refreshPlayerState();
    }
  }
}
