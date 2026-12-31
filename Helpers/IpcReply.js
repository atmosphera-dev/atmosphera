.pragma library

// What an IPC function that can refuse a call replies: "ok", or for a reason
// "error: <reason>". That is always one line, whatever a quoted argument contains, as
// `atmosphera ipc` takes only one line for a refusal.
function result(reason) {
  return reason ? "error: " + reason.replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]+/g, " ") : "ok";
}
