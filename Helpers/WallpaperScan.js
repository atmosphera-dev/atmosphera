.pragma library

function findCommand(directory, recursive, filters) {
    const args = ["find", "-L", directory];
    if (!recursive)
        args.push("-maxdepth", "1", "-mindepth", "1");
    args.push("-type", "f", "(");
    for (let i = 0; i < filters.length; i++) {
        if (i > 0)
            args.push("-o");
        args.push("-iname", filters[i]);
    }
    args.push(")", "-printf", "%T@|%p\\0");
    return args;
}

function scanPaths(output, showHidden, order, random = Math.random) {
    const files = [];
    for (const line of output.split("\0")) {
        if (line === "")
            continue;
        const separator = line.indexOf("|");
        const path = separator === -1 ? line : line.slice(separator + 1);
        const time = separator === -1 ? 0 : parseFloat(line.slice(0, separator));
        const name = path.split("/").pop();
        if (showHidden || !name.startsWith("."))
            files.push({ path, time, name });
    }

    if (order === "random") {
        for (let i = files.length - 1; i > 0; i--) {
            const j = Math.floor(random() * (i + 1));
            const temp = files[i];
            files[i] = files[j];
            files[j] = temp;
        }
    } else {
        files.sort(function compareFiles(a, b) {
            if (order === "date_desc")
                return b.time - a.time;
            if (order === "date_asc")
                return a.time - b.time;
            if (order === "name_desc")
                return b.name.localeCompare(a.name);
            return a.name.localeCompare(b.name);
        });
    }
    return files.map(file => file.path);
}

// One running find. A ticket settles once, by finishing or by being cancelled,
// and from then on no longer reaches the process.
function createTicket() {
    return { process: null, settled: false };
}

// Whether this is the ticket's end; its result is only used then.
function settleTicket(ticket) {
    if (ticket.settled)
        return false;
    ticket.settled = true;
    ticket.process = null;
    return true;
}

// A process that already finished while it was started is not kept.
function adoptProcess(ticket, process) {
    if (!ticket.settled)
        ticket.process = process;
}

function cancelTicket(ticket) {
    const process = ticket.process;
    if (settleTicket(ticket) && process)
        process.running = false;
}

// null means the scan is obsolete or still has work; [] is a publishable result.
function finishScan(scan, active) {
    if (active !== scan || --scan.pending)
        return null;
    return scan.results[0];
}

function directoryPaths(output, showHidden) {
    return output.split("\0").filter(function visibleDirectory(path) {
        return path !== "" && (showHidden || !path.split("/").pop().startsWith("."));
    });
}

function plan(mode, rootPath, currentBrowsePath) {
    const browseDirectory = mode === "browse" ? currentBrowsePath : "";
    const directories = [{ path: mode === "browse" ? browseDirectory : rootPath, recursive: mode === "recursive" }];
    return { directories, browseDirectory };
}

function publishedLists(lists, screenName, files, directories) {
    return Object.assign({}, lists, { [screenName]: { files, directories } });
}

function retainScreens(lists, screens) {
    const retained = {};
    for (const screen of screens) {
        if (lists[screen.name])
            retained[screen.name] = lists[screen.name];
    }
    return retained;
}
