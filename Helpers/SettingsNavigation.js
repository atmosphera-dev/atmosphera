.pragma library

// One request to show a Settings page. subTab is -1 when only the tab was asked for.
function request(tabId, subTab) {
  return {
    tabId: tabId,
    subTab: Number.isInteger(subTab) && subTab >= 0 ? subTab : -1
  };
}

// What to do with a request while selectedTabId is selected and loadedTabId is
// the tab whose page is loaded: "apply" it, "wait" for its page, or "drop" it
// because another tab was selected since.
function nextStep(request, selectedTabId, loadedTabId) {
  if (!request || request.tabId !== selectedTabId)
    return "drop";
  return request.tabId === loadedTabId ? "apply" : "wait";
}
