.pragma library

// Where a request can be shown. Qt keeps a nameless placeholder screen while no
// output is connected; nothing shown there is visible to anyone.
//
// lost lists the outputs a compositor closed this request's window on, once per
// window. An output that closed it twice while connected is not offered again,
// so a refusing compositor ends in a cancelled request, not in a loop.
function outputFor(screens, current, focused, lost) {
    var live = screens.filter(screen => screen && screen.name && lost.filter(output => output === screen).length < 2);
    if (live.includes(current))
        return current;
    return live.includes(focused) ? focused : live[0] || null;
}
