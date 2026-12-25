.pragma library

// niri's Outputs reply as the shell's display records, by output name.
// Throws when the reply is not a map of outputs.
function project(outputs) {
  const records = {};
  for (const [name, output] of Object.entries(outputs)) {
    const logical = output.logical;
    const index = output.currentMode;
    const mode = index == null ? null : output.modes?.[index];
    records[name] = {
      name: name,
      connected: true,
      scale: logical?.scale ?? 1,
      width: logical?.width ?? 0,
      height: logical?.height ?? 0,
      x: logical?.x ?? 0,
      y: logical?.y ?? 0,
      physical_width: output.physicalSize?.[0] ?? 0,
      physical_height: output.physicalSize?.[1] ?? 0,
      refresh_rate: mode?.refreshRate ?? 0,
      vrr_supported: !!output.vrrSupported,
      vrr_enabled: !!output.vrrEnabled,
      transform: logical?.transform?.wireName ?? ""
    };
  }
  return records;
}

// One owner for reading the outputs again whenever something says they changed.
//
// At most one read is in flight. A change reported meanwhile makes its answer
// too old to use, so it is dropped and followed by exactly one more read.
// `port` supplies the native side:
//   available()              a read can be sent now
//   send()                   send it and return the reply
//   observe(reply, done)     call done(reply) once finished; false if no reply
//   cancel()                 stop observing and cancel the observed reply
//   schedule(retry)          call start() later; retry: after a failure
//   unschedule()             forget a scheduled start()
//   accept(records)          publish the outputs
//   failed(message)          report a failed read
function createReader(port) {
  let change = {};
  let current = null;

  function refresh() {
    change = {};
    port.unschedule();
    start();
  }

  function start() {
    if (current || !port.available())
      return;
    // Take the slot before sending: sending can report a new peer, and that
    // retires this read or replaces it.
    const read = {
      change
    };
    current = read;
    let reply = null;
    try {
      reply = port.send();
    } catch (error) {
      settle(read, String(error));
      return;
    }
    if (current !== read) {
      reply?.cancel();
      return;
    }
    if (!port.observe(reply, done => settle(read, done.isError ? done.error.message : "", done.value)))
      settle(read, "IPC returned no reply");
  }

  function settle(read, error, value) {
    if (current !== read)
      return;
    current = null;
    let records = null;
    if (!error) {
      try {
        records = project(value);
      } catch (exception) {
        error = String(exception);
      }
    }
    // Schedule before telling anyone, who may retire this peer in response.
    if (read.change !== change)
      port.schedule(false);
    else if (error)
      port.schedule(true);
    if (error)
      port.failed(error);
    else if (read.change === change)
      port.accept(records);
  }

  // The peer is gone: nothing it still sends may be used.
  function retire() {
    change = {};
    current = null;
    port.unschedule();
    port.cancel();
  }

  return {
    refresh,
    start,
    retire
  };
}
