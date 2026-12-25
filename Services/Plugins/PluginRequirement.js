.pragma library

// Which newer shell a plugin asks for.

const NAMES = {atmosphera: "Atmosphera", noctalia: "Noctalia"};

// {track, requiredVersion} of the first unmet minimum, or null. An unknown
// shell version ("") and a Noctalia minimum that isn't a version aren't judged.
function missing(metadata, shellVersion, noctaliaMajor, compareVersions, versionParts) {
    const atmosphera = metadata.minAtmospheraVersion;
    if (atmosphera && shellVersion && compareVersions(atmosphera, shellVersion) > 0)
        return {track: "atmosphera", requiredVersion: atmosphera};
    const noctalia = metadata.minNoctaliaVersion;
    if (noctalia && versionParts(noctalia)[0] > noctaliaMajor)
        return {track: "noctalia", requiredVersion: noctalia};
    return null;
}

// The names of the shells that the given unmet requirements are about.
function newerShell(requirements) {
    return Object.keys(NAMES).filter(track => requirements.some(needed => needed.track === track)).map(track => NAMES[track]).join(" or ");
}
