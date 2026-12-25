.pragma library

// Players here are entries of MediaService.getAvailablePlayers(): a player, or a
// pair made of two players of one browser. A pair is built anew each time, so it
// is recognized by the player its commands go to, never by its place in a list.
function controlTarget(player) {
    return player?._controlTarget ?? player ?? null;
}

function indexOf(players, player) {
    const target = controlTarget(player);
    return target === null ? -1 : players.findIndex(candidate => controlTarget(candidate) === target);
}

// The player shown without a new choice: one that is playing, the preferred one,
// the one shown so far, then the first.
function choose(players, current, preferred, playing) {
    const wanted = String(preferred || "").toLowerCase();
    return players.find(player => player.playbackState === playing)
        ?? (wanted ? players.find(player => String(player.identity || "").toLowerCase().includes(wanted)) : undefined)
        ?? players[indexOf(players, current)]
        ?? players[0]
        ?? null;
}

// What a seek started on: the player that is moved and the one whose track and
// position are shown, each with its track at that moment.
function captureTracks(player) {
    const target = controlTarget(player);
    const source = player?._stateSource ?? target;
    return {
        "target": target,
        "targetTrack": target?.uniqueId,
        "source": source,
        "sourceTrack": source?.uniqueId
    };
}

function stillOnTracks(seek, player) {
    return seek.target !== null && controlTarget(player) === seek.target
        && seek.target.uniqueId === seek.targetTrack && seek.source.uniqueId === seek.sourceTrack;
}
