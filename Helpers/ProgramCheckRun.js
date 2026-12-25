.pragma library

// Runs program checks one after another. Each check keeps the property and
// command it was made with, so a result can only be published where it belongs.
// `launch(command, done)` runs one check and calls done(success) once;
// `publish(property, success)` gets every result that still counts;
// `finished()` runs when a complete round has ended, once per round.
function create(launch, publish, finished) {
    let queue = [];
    let active = null;

    function settle(check, success) {
        if (active !== check)
            return;
        active = null;
        if (!check.superseded) {
            publish(check.property, success);
            if (check.round && --check.round.left === 0)
                finished();
        }
        next();
    }

    function next() {
        if (active || queue.length === 0)
            return;
        const check = queue.shift();
        active = check;
        launch(check.command, success => settle(check, success));
    }

    // Replaces everything asked before. The running check still has to end, but
    // its result no longer counts.
    function all(commands) {
        const round = {left: Object.keys(commands).length};
        if (active)
            active.superseded = true;
        queue = Object.keys(commands).map(property => ({property: property, command: commands[property].slice(), round: round, superseded: false}));
        next();
    }

    function one(property, command) {
        if (!queue.some(check => check.property === property))
            queue.push({property: property, command: command.slice(), round: null, superseded: false});
        next();
    }

    return {all, one};
}

function expandHome(path, home) {
    return path === "~" || path.startsWith("~/") ? home + path.slice(1) : path;
}

// Prints the position of every argument that is a directory.
const DIRECTORY_PROGRAM = 'i=0; for path in "$@"; do if [ -d "$path" ]; then echo "$i"; fi; i=$((i + 1)); done';

function directoryCommand(paths, home) {
    return ["sh", "-c", DIRECTORY_PROGRAM, "sh"].concat(paths.map(path => expandHome(path, home)));
}

// The rows whose positions were printed; none if the output is not from the program.
function present(rows, output) {
    const lines = output.split("\n").filter(line => line !== "");
    const valid = lines.every((line, index) => /^\d+$/.test(line) && Number(line) < rows.length && (index === 0 || Number(line) > Number(lines[index - 1])));
    return valid ? lines.map(line => rows[Number(line)]) : [];
}
