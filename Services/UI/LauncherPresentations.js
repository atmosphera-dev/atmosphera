.pragma library

// Plugin providers outlive the launchers that show them, and several launchers
// can exist at once: one closing on a screen while another opens. The map holds
// the one launcher that presents each provider, from its opening to its closing.

function presenter(presentations, provider) {
    return presentations.get(provider) || null;
}

// Returns whether a new presentation started. The previous launcher's one is
// closed first, so a provider sees every onOpened matched by one onClosed.
function present(presentations, provider, launcher) {
    const previous = presenter(presentations, provider);
    if (previous === launcher)
        return false;
    if (previous)
        retire(presentations, provider, previous);
    // The provider's onClosed can have given it to a newer launcher.
    if (presenter(presentations, provider))
        return false;
    presentations.set(provider, launcher);
    if ("launcher" in provider)
        provider.launcher = launcher;
    if (provider.onOpened)
        provider.onOpened();
    return true;
}

// Ends the presentation of a provider that is about to be destroyed, whoever has it.
function end(presentations, provider) {
    const launcher = presenter(presentations, provider);
    return launcher ? retire(presentations, provider, launcher) : false;
}

// Returns whether this launcher was the presenter. A late close or destruction
// of any other launcher leaves the current presentation alone.
function retire(presentations, provider, launcher) {
    if (presenter(presentations, provider) !== launcher)
        return false;
    presentations.delete(provider);
    if (provider.onClosed)
        provider.onClosed();
    return true;
}
