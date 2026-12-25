.pragma library

// Who needs a shared producer right now. Each acquire returns a receipt of its
// own, so a consumer can only ever give back its own demand. Names are the older
// contract, kept for installed plugins: one slot per name, whoever registers it.
function create(changed) {
    let receipts = [];
    const names = new Set();

    function count() {
        return receipts.length + names.size;
    }

    function acquire(label) {
        const receipt = {"label": String(label)};
        receipts.push(receipt);
        changed(count());
        return receipt;
    }

    function release(receipt) {
        if (!receipts.includes(receipt))
            return false;
        receipts = receipts.filter(held => held !== receipt);
        changed(count());
        return true;
    }

    function registerName(name) {
        if (names.has(name))
            return false;
        names.add(name);
        changed(count());
        return true;
    }

    function unregisterName(name) {
        if (!names.delete(name))
            return false;
        changed(count());
        return true;
    }

    function hasName(name) {
        return names.has(name);
    }

    return {
        "count": count,
        "acquire": acquire,
        "release": release,
        "registerName": registerName,
        "unregisterName": unregisterName,
        "hasName": hasName
    };
}
