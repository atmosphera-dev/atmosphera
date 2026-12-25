.pragma library

// The line protocol of Scripts/python/src/network/bluetooth-pair.py.

const kinds = ["pin", "passkey", "confirm", "authorize", "service", "display"];

// Bluetooth SIG names of the services a paired device commonly asks for.
const serviceNames = {
  "1105": "Object Push",
  "1106": "File Transfer",
  "1108": "Headset",
  "110a": "Audio Source",
  "110b": "Audio Sink",
  "110c": "Remote Control Target",
  "110d": "Advanced Audio",
  "110e": "Remote Control",
  "1112": "Headset Gateway",
  "1115": "Personal Area Network User",
  "1116": "Network Access Point",
  "1117": "Group Ad-hoc Network",
  "111e": "Hands-Free",
  "111f": "Hands-Free Gateway",
  "1124": "Human Interface Device",
  "112f": "Phonebook Access",
  "1132": "Message Access",
  "1812": "Human Interface Device"
};

// Any prompt line, even a broken one, can hold a code and must not be logged.
function isPromptLine(line) {
  return line.startsWith("PROMPT");
}

// Attempt 0 means that no attempt is wanted.
function isCurrentAttempt(lineAttempt, wantedAttempt) {
  return wantedAttempt !== 0 && lineAttempt === wantedAttempt;
}

function parsePrompt(line, deviceName) {
  if (!line.startsWith("PROMPT "))
    return null;
  let data;
  try {
    data = JSON.parse(line.slice("PROMPT ".length));
  } catch (error) {
    return null;
  }
  if (!Number.isInteger(data?.id) || !kinds.includes(data.kind))
    return null;
  return {
    id: data.id,
    kind: data.kind,
    code: String(data.code ?? ""),
    entered: data.entered ?? 0,
    service: String(data.service ?? ""),
    deviceName: deviceName
  };
}

// The prompt to show after one helper line. Lines of another attempt change nothing.
function nextPrompt(prompt, line, lineAttempt, wantedAttempt, deviceName) {
  if (!isCurrentAttempt(lineAttempt, wantedAttempt))
    return prompt;
  if (line.startsWith("PROMPT_CLEARED "))
    return prompt && line === "PROMPT_CLEARED " + prompt.id ? null : prompt;
  return parsePrompt(line, deviceName) ?? prompt;
}

function takesCode(prompt) {
  return prompt?.kind === "pin" || prompt?.kind === "passkey";
}

function asksConsent(prompt) {
  return ["confirm", "authorize", "service"].includes(prompt?.kind);
}

// The helper waits until the user answers these.
function needsAnswer(prompt) {
  return takesCode(prompt) || asksConsent(prompt);
}

function isOnAdapter(devicePath, adapterPath) {
  return adapterPath !== "" && devicePath.startsWith(adapterPath + "/");
}

// Compares two targets of BluetoothService.pairingTarget().
function isSameDevice(first, second) {
  return !!first && !!second && first.path === second.path && first.device === second.device;
}

// Refusals are kept as "<adapter address>/<device>". A record of the device alone counts on
// every adapter: earlier versions saved those, and so does a refusal on an unknown adapter.
// A false record is a later exception from it. An unknown adapter can't rule out a refusal.
function isWithheld(records, adapter, device) {
  return !adapter || (records[adapter + "/" + device] ?? !!records[device]);
}

// The records after a refusal, or after the user allowed the device on this adapter only.
// Returns the same object if nothing changes.
function withConsent(records, adapter, device, withheld) {
  if (!device || (!adapter && !withheld))
    return records;
  const key = adapter ? adapter + "/" + device : device;
  const next = adapter ? Object.assign({}, records) : withoutExceptions(records, device);
  if (withheld)
    next[key] = true;
  else if (records[device])
    next[key] = false;
  else
    delete next[key];
  return JSON.stringify(next) === JSON.stringify(records) ? records : next;
}

// A copy without what allows this device on single adapters.
function withoutExceptions(records, device) {
  const next = {};
  for (const key of Object.keys(records)) {
    if (records[key] || !key.endsWith("/" + device))
      next[key] = records[key];
  }
  return next;
}

// Whether the saved file could be read. An empty one has nothing to lose.
function holdsRecords(text) {
  if (text.trim() === "")
    return true;
  try {
    const data = JSON.parse(text);
    return typeof data === "object" && data !== null && !Array.isArray(data);
  } catch (error) {
    return false;
  }
}

// The stdin line that answers the prompt, or "" when this ID cannot be answered.
function answerLine(prompt, id, accept, value) {
  if (!prompt || prompt.id !== id || !needsAnswer(prompt))
    return "";
  const answer = {
    id: id,
    accept: accept
  };
  if (accept && takesCode(prompt))
    answer.value = String(value);
  return JSON.stringify(answer) + "\n";
}

function serviceName(uuid) {
  const assigned = /^0000([0-9a-f]{4})-0000-1000-8000-00805f9b34fb$/.exec(uuid.toLowerCase());
  return (assigned && serviceNames[assigned[1]]) || uuid;
}
