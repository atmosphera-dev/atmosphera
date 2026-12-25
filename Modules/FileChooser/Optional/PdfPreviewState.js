.pragma library

// One state for a document and the page drawn from it. states names the enum
// values, so this file does not import the optional QtPdf module.
//
// A page can fail while its document stays ready. While another document loads,
// the page still reports the previous one, so it only counts once that is done.
function previewState(document, page, states) {
    if (document === states.documentError)
        return "error";
    if (document !== states.documentReady)
        return "loading";
    return page === states.pageError ? "error" : page === states.pageReady ? "ready" : "loading";
}
