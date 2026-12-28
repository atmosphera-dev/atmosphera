.pragma library

// The command that runs argv through Scripts/python/command-group.py, which
// describes the modes: "end", "leave", "relay" and "finish". With all but the
// last, stdin has to stay open for as long as the command is wanted.
function command(shellDir, mode, argv) {
    return ["python3", "-ISB", shellDir + "/Scripts/python/command-group.py", mode].concat(argv);
}
