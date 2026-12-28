.pragma library

// The factory belongs to this shared library, never to the first caller.
// Recompiling inline QML per invocation retains native compilation state even
// after the child is destroyed. Only the component is shared, not its children.
var childComponent = null;
var statusComponent = null;
var streamComponent = null;

// Run a cooperative foreground worker. Its stdin stays open for the entire
// ownership window. The caller owns the exact returned child and closes stdin
// to revoke; the worker determines when cleanup is complete and exits.
function open(parent, command, receive, complete) {
    if (streamComponent === null)
        streamComponent = Qt.createComponent(Qt.resolvedUrl("OwnedProcessStream.qml"));
    const process = streamComponent.createObject(parent, {command: command});
    if (!process)
        throw new Error(streamComponent.errorString());
    let terminal = false;
    let started = false;

    function finish(error) {
        if (terminal)
            return;
        terminal = true;
        process.destroy();
        complete(error);
    }

    function observeStarted() {
        started = true;
    }

    function observeRunning() {
        if (!started && !process.running)
            finish("Worker failed to start");
    }

    function observeExit(code, status) {
        finish(code === 0 && status === 0 ? "" : "Worker failed (exit " + code + ", status " + status + ")");
    }

    process.received.connect(receive);
    process.started.connect(observeStarted);
    process.runningChanged.connect(observeRunning);
    process.exited.connect(observeExit);
    process.running = true;
    return process;
}

// A fresh child/collectors per invocation. No queue, retries, caller state or
// settings payload in command construction. The parent owns stage settlement.
// The command reads `input`, or nothing if that is null, and then its end.
function run(parent, command, input, complete) {
    return start(parent, command, input, collectingChild, complete);
}

// As run(), for a caller that only needs the exit status: output is read and
// dropped, so stdout and stderr of the result are empty.
function runStatus(parent, command, complete) {
    return start(parent, command, null, statusChild, complete);
}

// As run(), for a process that build() makes with its command already set.
// build() may throw or return nothing; that settles as a failure too.
function runBuilt(build, complete) {
    return own(build, null, complete);
}

// As run(), for a command made by CommandGroup.command(): it ends with all it
// started when the parent goes away or stop() is called.
function runGroup(parent, command, complete) {
    return own(builder(parent, command, collectingChild), null, complete, true);
}

// End a process of runGroup() whose result is no longer wanted.
function stop(process) {
    process.running = false;
    // A start that Quickshell had not carried out yet ends without a signal.
    if (!process.running)
        process.destroy();
}

// Whether the command ended by itself, with any exit code. If it could not
// start or crashed, its result says nothing about what it was asked.
function ranToEnd(result) {
    return result.exitStatus === 0;
}

// The exit code of a result as a number, -1 when the command didn't run to its end.
function exitCode(result) {
    return ranToEnd(result) ? result.exitCode : -1;
}

function outputText(stream) {
    return stream ? String(stream.text || "") : "";
}

function collectingChild() {
    if (childComponent === null)
        childComponent = Qt.createComponent(Qt.resolvedUrl("OwnedProcessChild.qml"));
    return childComponent;
}

function statusChild() {
    if (statusComponent === null)
        statusComponent = Qt.createComponent(Qt.resolvedUrl("OwnedProcessStatus.qml"));
    return statusComponent;
}

function start(parent, command, input, childFor, complete) {
    return own(builder(parent, command, childFor), input, complete);
}

function builder(parent, command, childFor) {
    return function () {
        if (!command || command.length === 0 || !command[0])
            return null;
        const component = childFor();
        const child = component.createObject(parent);
        if (!child)
            throw new Error(component.errorString());
        child.command = command;
        return child;
    };
}

// Owns the process that build() returns until it ends, and completes once.
// holdsStdin: stdin stays open until the process ends, for a command that stops
// when it closes. Nobody else may be left waiting for input that never comes.
function own(build, input, complete, holdsStdin) {
    var process = null;
    var terminal = false;
    var started = false;
    var armed = false;

    function finish(success, error, code, status) {
        if (terminal)
            return;
        terminal = true;
        var result = {
            "success": success, "error": error, "exitCode": code,
            "exitStatus": status, "stdout": process ? outputText(process.stdout) : "",
            "stderr": process ? outputText(process.stderr) : ""
        };
        if (process)
            process.destroy();
        complete(result);
    }

    try {
        process = build();
        if (!process) {
            finish(false, "Empty child command", null, null);
            return null;
        }
        // Quickshell only closes the stdin of a process that runs already.
        process.stdinEnabled = true;
        process.started.connect(function () {
            started = true;
            if (input !== undefined && input !== null)
                process.write(input);
            if (holdsStdin !== true)
                process.stdinEnabled = false;
        });
        process.exited.connect(function (code, status) {
            finish(status === 0 && code === 0,
                   status === 0 && code === 0 ? "" : "Child failed (exit " + code + ", status " + status + ")", code, status);
        });
        process.runningChanged.connect(function () {
            // Official 0.3.1 emits no runningChanged for post-reload deferral.
            // FailedToStart clears running without an exited signal.
            if (armed && !started && !process.running && !terminal)
                finish(false, "Child failed to start", null, null);
        });
        armed = true;
        process.running = true;
    } catch (error) {
        if (!terminal)
            finish(false, "Could not create/start child", null, null);
        else
            throw error;
    }
    return process;
}
