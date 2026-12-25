.pragma library

// The bundled demo lock screen as `general.lockScreenPlugin` names it: bare, or
// with the hash of the source it was installed from. Its settings belong to that
// exact name. Returns "" for every other lock screen.
function demoKey(selection) {
    return /^([a-f0-9]{6}:)?demo-custom-lockscreen$/.test(selection) ? selection : "";
}

// Where the shell keeps the settings of this plugin; `legacy` counts only while
// `user` holds none. `configDir` ends in a slash.
function settingsFiles(configDir, key) {
    return {
        user: configDir + "settings/plugins/" + key + ".json",
        legacy: configDir + "plugins/" + key + "/settings.json"
    };
}
