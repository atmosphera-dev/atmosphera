import QtQml

// Keeps what a placement's API did when its row was replaced. The shell
// destroys a retired API in its own time, often before a fixture's next step,
// so the facts are taken while it still exists and read here afterwards.
QtObject {
  id: root
  // A ready API. Attach before the change that replaces its row.
  required property var api
  // Optional facts of the caller's own, taken at the same moment.
  property var capture: null

  property var context: null
  property bool retired: false
  property bool editorRefused: false
  property bool contextEnded: false
  property var captured: null
  property bool destroyed: false

  function observe() {
    if (retired || api.settingsError !== "overlay-identity" || api.settingsReady || api.pluginSettings !== null)
      return;
    retired = true;
    editorRefused = api.createSettingsEditor() === null;
    contextEnded = !context.current();
    captured = capture ? capture() : null;
  }
  function finish() {
    destroyed = true;
    api = null;
  }
  // The last step of a retirement, or an error that names the missing one.
  function complete() {
    if (!destroyed)
      return false;
    if (!retired || !editorRefused || !contextEnded || context.current())
      throw new Error("PLACEMENT_RETIREMENT_ASSERT: " + JSON.stringify({
                                                                         retired: retired,
                                                                         editorRefused: editorRefused,
                                                                         contextEnded: contextEnded
                                                                       }));
    return true;
  }
  Component.onCompleted: {
    if (!api.settingsReady || !api.settingsContext.current())
      throw new Error("PLACEMENT_RETIREMENT_ASSERT: attached to an API that is not ready");
    context = api.settingsContext;
    api.settingsErrorChanged.connect(observe);
    api.settingsReadyChanged.connect(observe);
    api.pluginSettingsChanged.connect(observe);
    api.Component.destruction.connect(finish);
  }
}
