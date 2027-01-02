.pragma library

// Trust contract for new enterprise (802.1X) Wi-Fi profiles. Without a CA and
// an exact server name, NetworkManager offers the password to any access point
// that uses the same SSID. Pure value checks: no Qt, no IO. Results carry a
// code, never the input.
//   validate(identity, password, config) -> {ok, code, value}

var EAP_METHODS = ["peap", "ttls"];
var PHASE2_METHODS = ["mschapv2", "pap", "mschap", "chap"];
var FIELDS = ["eap", "phase2", "anonIdentity", "caCert", "domainMatch"];

var MESSAGE_KEYS = {
    "enterprise-ca-required": "wifi.enterprise.error-ca-required",
    "enterprise-ca-invalid": "wifi.enterprise.error-ca-invalid",
    "enterprise-server-required": "wifi.enterprise.error-server-required",
    "enterprise-server-invalid": "wifi.enterprise.error-server-invalid",
    "enterprise-identity-required": "wifi.enterprise.error-identity-required",
    "enterprise-password-required": "wifi.enterprise.error-password-required",
    "enterprise-input-invalid": "wifi.enterprise.error-input-invalid"
};

function refuse(code) {
    return { "ok": false, "code": code, "value": null };
}

// The translation key for a refusal code, or "" for any other text.
function messageKey(code) {
    return Object.prototype.hasOwnProperty.call(MESSAGE_KEYS, code) ? MESSAGE_KEYS[code] : "";
}

function hasNul(text) {
    return text.indexOf("\u0000") !== -1;
}

// Copy the known fields as strings; null when any of them has another type.
function readFields(config) {
    if (Object.prototype.toString.call(config) !== "[object Object]")
        return null;
    var fields = {};
    for (var i = 0; i < FIELDS.length; i++) {
        var value = config[FIELDS[i]];
        if (value === undefined || value === null)
            value = "";
        if (typeof value !== "string")
            return null;
        fields[FIELDS[i]] = value;
    }
    return fields;
}

// NetworkManager's certificate schemes: an absolute path, a local file URI or
// a PKCS#11 token. Whether the certificate exists is NetworkManager's to say.
function isCertificateSource(source) {
    if (hasNul(source))
        return false;
    if (source.indexOf("pkcs11:") === 0)
        return source.length > "pkcs11:".length;
    var path = source.indexOf("file://") === 0 ? source.slice("file://".length) : source;
    return path.charAt(0) === "/" && path.charAt(path.length - 1) !== "/";
}

function isDnsName(name) {
    if (name.length > 253)
        return false;
    var labels = name.split(".");
    for (var i = 0; i < labels.length; i++) {
        if (labels[i].length > 63 || !/^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?$/.test(labels[i]))
            return false;
    }
    return true;
}

// Exact names for domain-match, separated by ";". Returns "" when any is not a
// DNS name. Spelling is checked before lowercasing, which can turn other
// scripts into ASCII letters.
function normalizeServerNames(text) {
    var names = text.split(";");
    for (var i = 0; i < names.length; i++) {
        names[i] = names[i].trim();
        if (!isDnsName(names[i]))
            return "";
        names[i] = names[i].toLowerCase();
    }
    return names.join(";");
}

function validate(identity, password, config) {
    var fields = readFields(config);
    if (!fields || typeof identity !== "string" || typeof password !== "string")
        return refuse("enterprise-input-invalid");
    var eap = fields.eap || "peap";
    var phase2 = fields.phase2 || "mschapv2";
    if (EAP_METHODS.indexOf(eap) === -1 || PHASE2_METHODS.indexOf(phase2) === -1 || hasNul(identity) || hasNul(password) || hasNul(fields.anonIdentity))
        return refuse("enterprise-input-invalid");
    if (fields.caCert === "")
        return refuse("enterprise-ca-required");
    if (!isCertificateSource(fields.caCert))
        return refuse("enterprise-ca-invalid");
    if (fields.domainMatch.trim() === "")
        return refuse("enterprise-server-required");
    var domainMatch = normalizeServerNames(fields.domainMatch);
    if (domainMatch === "")
        return refuse("enterprise-server-invalid");
    if (identity === "")
        return refuse("enterprise-identity-required");
    if (password === "")
        return refuse("enterprise-password-required");
    return {
        "ok": true,
        "code": "",
        "value": {
            "identity": identity,
            "password": password,
            "eap": eap,
            "phase2": phase2,
            "anonIdentity": fields.anonIdentity,
            "caCert": fields.caCert,
            "domainMatch": domainMatch
        }
    };
}
