import QtQuick
import qs.Services.Plugins

// One construction attempt, distinct from native editor or popup lifetime.
Loader {
  id: root
  property var _attempt: null

  onLoaded: _settle(_attempt, item, "")
  onStatusChanged: {
    if (status === Loader.Error && _attempt)
      _settle(_attempt, null, PluginLoader.failureMessage(null, _attempt.url));
  }

  function loadPage(entryPoint, url, api, context, complete) {
    clearPage();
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
      if (page)
        PluginLoader.applyLateContext(page, attempt.entryPoint, attempt.context, {});
      if (root._attempt === attempt) {
        root._attempt = null;
        attempt.complete(page, error);
      }
    });
  }

  function clearPage() {
    _attempt = null;
    source = "";
  }
}
