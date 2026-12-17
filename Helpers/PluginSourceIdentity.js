.pragma library
.import "sha256.js" as Crypto

function systemShellDir(shellDir, envSystemDir) {
    const systemDir = typeof envSystemDir === "string" ? envSystemDir.trim() : "";
    return systemDir || shellDir;
}

function builtinPath(shellDir) {
    return shellDir + "/builtin/plugins";
}

function builtinUrl(shellDir) {
    return "file://" + builtinPath(shellDir);
}

function sourceHash(url) {
    return Crypto.sha256(url).substring(0, 6);
}
