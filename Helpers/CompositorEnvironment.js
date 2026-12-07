.pragma library

function isMangoDesktop(currentDesktop) {
    return (currentDesktop || "").toLowerCase().includes("mango");
}
