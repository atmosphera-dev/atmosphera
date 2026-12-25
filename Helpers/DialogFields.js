.pragma library

// Survey fields as the dialog shows them: [{label, default}], in order. Empty
// texts, repeated labels and an empty list are all valid.
function admit(rows) {
    if (!Array.isArray(rows))
        return null;
    const fields = [];
    for (const row of rows) {
        if (row === null || typeof row !== "object" || typeof row.label !== "string" || typeof row.default !== "string")
            return null;
        fields.push({ label: row.label, default: row.default });
    }
    return fields;
}

// payload: a list, base64 JSON from the command line, or plain JSON from a direct
// IPC call. null when it holds no valid fields.
function read(payload, atob) {
    if (typeof payload !== "string")
        return admit(payload);
    for (const decode of [atob, text => text]) {
        try {
            const fields = admit(JSON.parse(decode(payload)));
            if (fields)
                return fields;
        } catch (error) {
            // Not this form.
        }
    }
    return null;
}

// The survey's reply: label and value pairs in field order, "-" for an empty value.
function reply(fields, values) {
    return fields.map((field, index) => field.label + " " + (values[index] || "-")).join(" ");
}
