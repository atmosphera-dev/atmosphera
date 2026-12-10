.pragma library
.import "sha256.js" as Crypto

function builtinUrl(shellDir) {
    return "file://" + shellDir + "/builtin/plugins";
}

function sourceHash(url) {
    return Crypto.sha256(url).substring(0, 6);
}
