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
function run(parent, command, input, complete) {
    return start(parent, command, input, collectingChild, complete);
}

// As run(), for a caller that only needs the exit status: output is read and
// dropped, so stdout and stderr of the result are empty.
function runStatus(parent, command, complete) {
    return start(parent, command, null, statusChild, complete);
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
            "exitStatus": status, "stdout": process ? String(process.stdout.text || "") : "",
            "stderr": process ? String(process.stderr.text || "") : ""
        };
        if (process)
            process.destroy();
        complete(result);
    }

    try {
        if (!command || command.length === 0 || !command[0]) {
            finish(false, "Empty child command", null, null);
            return null;
        }
        const component = childFor();
        process = component.createObject(parent);
        if (!process)
            throw new Error(component.errorString());
        process.command = command;
        process.stdinEnabled = input !== undefined && input !== null;
        process.started.connect(function () {
            started = true;
            if (input !== undefined && input !== null) {
                process.write(input);
                process.stdinEnabled = false;
            }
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
