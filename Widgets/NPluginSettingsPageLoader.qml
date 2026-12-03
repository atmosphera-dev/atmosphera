import QtQuick
import Quickshell
import qs.Services.Plugins

// One construction attempt, distinct from native editor or popup lifetime.
Loader {
  id: root
  property var _attempt: null
  property QtObject selectedApi: null
  readonly property PluginViewFeedback _pluginViewFeedback: _pluginShellRequests.feedback
  readonly property PluginViewPresentation _pluginShellRequests: PluginViewPresentation {
    view: root.item as Item
    api: root.selectedApi
    screen: root.QsWindow.window?.screen ?? null
    available: root.visible
  }

  onLoaded: _settle(_attempt, item, "")
  onStatusChanged: {
    if (status === Loader.Error && _attempt)
      _settle(_attempt, null, PluginLoader.failureMessage(null, _attempt.url));
  }

  function loadPage(entryPoint, url, api, context, complete) {
    clearPage();
    selectedApi = api;
    const attempt = {
      url: url,
      context: context,
      entryPoint: entryPoint,
      complete: complete,
      settled: false
    };
    _attempt = attempt;
    try {
      setSource(url, PluginLoader.initialProperties(entryPoint, url, api, context));
      // A local source can already be in Error without a status transition.
      if (status === Loader.Error)
        _settle(attempt, null, PluginLoader.failureMessage(null, url));
    } catch (error) {
      _settle(attempt, null, String(error));
    }
  }

  function _settle(attempt, page, error) {
    if (!attempt || _attempt !== attempt || attempt.settled)
      return;
    attempt.settled = true;
    // Defer host dismissal/swap until the Loader's construction stack unwinds.
    Qt.callLater(function () {
      if (root._attempt !== attempt)
        return;
      let readyPage = page;
      let failure = error;
      try {
        if (readyPage)
          PluginLoader.applyLateContext(readyPage, attempt.entryPoint, attempt.context, {});
      } catch (contextError) {
        readyPage = null;
        failure = String(attempt.url) + ": cannot apply settings context: " + (contextError?.message ?? String(contextError));
      }
      if (root._attempt !== attempt)
        return;
      root._attempt = null;
      if (!readyPage)
        root.source = "";
      attempt.complete(readyPage, failure);
    });
  }

  function clearPage() {
    _attempt = null;
    selectedApi = null;
    source = "";
  }
}
