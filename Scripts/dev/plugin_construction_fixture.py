"""Record the first binding and completion in disposable copies of real entries."""


def observe_entry(path, anchor, completion=None, *, expected="true", theme_binding=None):
    text = path.read_text()
    if text.count(anchor) != 1 or (completion and text.count(completion) != 1):
        raise ValueError(f"Construction fixture anchor changed: {path}")
    # A plain object records the first evaluation without notifying QML. The
    # live binding still follows the projection, so an early null cannot heal
    # the receipt when the host later changes pluginApi.
    props = """
  readonly property var construction: ({})
  readonly property color constructionColor: observeInitialTheme()?.mPrimary ?? "transparent"
  function observeInitialTheme() {
    if (!("firstApi" in construction)) {
      construction.firstApi = pluginApi ?? null;
      construction.firstTheme = pluginApi?.theme ?? null;
    }
    return pluginApi?.theme ?? null;
  }
  function recordConstruction() {
    const painted = constructionColor;
    construction.completeApi = pluginApi ?? null;
    construction.completeTheme = pluginApi?.theme ?? null;
    console.log("ENTRY_CONSTRUCTION " + JSON.stringify({
      ok: (EXPECTED) && constructionMatches(pluginApi, pluginApi?.theme), color: String(painted),
      plugin: pluginApi?.pluginId ?? "", role: pluginApi?.apiRole ?? "runtime"
    }));
  }
  function constructionMatches(api, theme) {
    return !!api && !!theme && pluginApi === api && api.theme === theme &&
      construction.firstApi === api && construction.firstTheme === theme &&
      construction.completeApi === api && construction.completeTheme === theme;
  }
  onPluginApiChanged: {
    if ("completeApi" in construction)
      console.log("ENTRY_CONSTRUCTION_REPOINT");
  }
"""
    if theme_binding:
        if text.count(theme_binding) != 1:
            raise ValueError(f"Theme binding fixture anchor changed: {path}")
        text = text.replace(theme_binding, "readonly property var theme: observeInitialTheme()", 1)
    if completion:
        text = text.replace(completion, completion + "\n    recordConstruction();", 1)
    else:
        props += "  Component.onCompleted: recordConstruction()\n"
    path.write_text(text.replace(anchor, anchor + "\n" + props.replace("EXPECTED", expected), 1))
