.pragma library

// Plugin providers outlive the launchers that show them, and several launchers
// can exist at once: one closing on a screen while another opens. The map holds
// the one launcher that presents each provider, from its opening to its closing.

function presenter(presentations, provider) {
    return presentations.get(provider) || null;
}

// Runs a provider's own callback. An error in it is reported and goes no
// further, so it cannot keep the launcher from its other providers.
function notify(provider, callback, report) {
    if (!provider[callback])
        return;
    try {
        provider[callback]();
    } catch (error) {
        report(callback, error);
    }
}

// Returns whether a new presentation started. The previous launcher's one is
// closed first, so a provider sees every onOpened matched by one onClosed.
function present(presentations, provider, launcher, report) {
    const previous = presenter(presentations, provider);
    if (previous === launcher)
        return false;
    if (previous)
        retire(presentations, provider, previous, report);
    // The provider's onClosed can have given it to a newer launcher.
    if (presenter(presentations, provider))
        return false;
    presentations.set(provider, launcher);
    if ("launcher" in provider)
        provider.launcher = launcher;
    notify(provider, "onOpened", report);
    return true;
}

// Ends the presentation of a provider that is about to be destroyed, whoever has it.
function end(presentations, provider, report) {
    const launcher = presenter(presentations, provider);
    return launcher ? retire(presentations, provider, launcher, report) : false;
}

// Returns whether this launcher was the presenter. A late close or destruction
// of any other launcher leaves the current presentation alone.
function retire(presentations, provider, launcher, report) {
    if (presenter(presentations, provider) !== launcher)
        return false;
    presentations.delete(provider);
    notify(provider, "onClosed", report);
    return true;
}
