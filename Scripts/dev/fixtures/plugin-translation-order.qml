import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  readonly property string mode: Quickshell.env("PHA_TRANSLATION_CASE")
  readonly property string key: "values-fixture"
  property string phase: "start"
  property var api: null
  property var retired: null
  property var held: ({})
  property string hold: ""
  property int notices: 0
  property int version: 0
  property int ignoredVersion: 0
  property int changes: 0
  property var observed: []
  property list<string> badCodes: ["es", "it", "nl"]

  property Item container: Item {}

  Connections {
    target: ToastService
    function onNotify(title, description, icon, type, duration, actionLabel, actionCallback) {
      if (type === "notice")
        root.notices++;
    }
  }

  function check(ok, message) {
    if (!ok)
      throw new Error("TRANSLATION_ORDER_ASSERT: " + message);
  }

  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }

  function language(code) {
    I18n.langCode = code;
    I18n.languageChanged(code);
  }

  function delivery(code, release) {
    if (hold.includes(code)) {
      check(!held[code], "one intercepted read per selected language");
      held[code] = release;
    } else {
      release();
    }
  }

  function release(code) {
    const callback = held[code];
    delete held[code];
    callback();
  }

  function load(next) {
    Service.loadPlugin(key, null, function (result) {
      try {
        check(result.status === "loaded", "Service loads the selected plugin");
        api = Service.getPluginAPI(key);
        check(!!api?.mainInstance, "real Main has been instantiated");
        phase = next;
      } catch (error) {
        fail(error);
      }
    });
  }

  function finish() {
    console.log("TRANSLATION_ORDER: PASS", mode);
    Qt.exit(0);
  }

  function drive() {
    if (phase === "start" && Settings.isLoaded && Registry.isPluginDownloaded(key)) {
      Service.pluginContainer = container;
      if (mode !== "fileview") {
        const service = Service;
        service["_fixtureTranslationDelivery"] = delivery;
      }
      language(mode === "startup" ? "fr" : "en");
      hold = mode === "startup" ? "fr" : "";
      phase = mode === "startup" ? "startup-held" : "loading";
      load(mode === "startup" ? "startup-settled" : "ready");
    } else if (phase === "startup-held" && held.fr) {
      check(!Service.getPluginAPI(key), "Main waits for its initial translation bundle");
      language("en");
      phase = "loading";
      release("fr");
    } else if (phase === "startup-settled") {
      check(api.mainInstance.atCreation === "en:English", "Main starts with one coherent current-language bundle");
      finish();
    } else if (phase === "ready") {
      check(api.tr("word") === "English", "real Main API reads selected English file");
      check(api.trp("items", 2) === "2 items" && api.hasTranslation("other") && !api.hasTranslation("missing"), "translation helpers retain their contracts");
      version = api.translationVersion;
      if (mode === "order") {
        api.translationVersionChanged.connect(() => observed.push([api.currentLanguage, api.tr("word"), api.tr("other")]));
        hold = "fr de";
        language("fr");
        language("de");
        phase = "reverse";
      } else if (mode === "retired") {
        language("fr");
        phase = "retire-ready";
      } else {
        language(badCodes[changes]);
        phase = "file-fallback";
      }
    } else if (phase === "reverse" && held.fr && held.de) {
      release("de");
      phase = "wait-new";
    } else if (phase === "wait-new" && api.translationVersion > version) {
      check(api.tr("word") === "German" && api.tr("other") === "Fallback", "newest consumer translation and fallback arrive together");
      release("fr");
      phase = "observe-order";
      settle.restart();
    } else if (phase === "retire-ready" && api.translationVersion > version) {
      retired = api;
      version = api.translationVersion;
      hold = "fr";
      check(Service.reloadPluginTranslations(key), "watcher refresh starts for registered API");
      phase = "retire-held";
    } else if (phase === "retire-held" && held.fr) {
      phase = "unloading";
      Service.unloadPlugin(key, true, function () {
        language("en");
        load("replaced");
      });
    } else if (phase === "replaced") {
      check(api !== retired && api.tr("word") === "English", "replacement has a different live API");
      ignoredVersion = api.translationVersion;
      release("fr");
      phase = "observe-retirement";
      settle.restart();
    } else if (phase === "file-fallback" && api.translationVersion > version) {
      check(api.currentLanguage === badCodes[changes] && api.tr("word") === "English" && api.tr("missing") === "!!missing!!", "malformed, non-object and missing primary each use English fallback");
      check(notices === 0, "language changes do not produce watcher notices");
      version = api.translationVersion;
      if (++changes < badCodes.length) {
        language(badCodes[changes]);
      } else {
        language("en");
        phase = "watch-ready";
      }
    } else if (phase === "watch-ready" && api.translationVersion > version) {
      version = api.translationVersion;
      check(!Object.keys(api.pluginFallbackTranslations).length, "English does not duplicate fallback");
      check(Service.reloadPluginTranslations(key), "watcher refresh is accepted");
      phase = "watch-published";
    } else if (phase === "watch-published" && api.translationVersion > version) {
      check(notices === 1 && api.translationVersion === version + 1, "current watcher emits one notice and one version");
      finish();
    }
  }

  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      try {
        root.drive();
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Timer {
    id: settle
    interval: 400
    onTriggered: {
      try {
        if (root.phase === "observe-order") {
          root.check(root.api.tr("word") === "German" && root.api.translationVersion === root.version + 1, "older completion cannot overwrite the current consumer or notify");
          root.check(JSON.stringify(root.observed) === '[["de","German","Fallback"]]', "single coherent notification");
        } else {
          root.check(root.notices === 0 && (!root.retired || root.retired.translationVersion === root.version), "retired watcher completion cannot publish or toast");
          root.check(root.api.tr("word") === "English" && root.api.translationVersion === root.ignoredVersion, "retired read cannot affect the replacement consumer");
        }
        root.finish();
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Timer {
    interval: 12000
    running: true
    onTriggered: root.fail("fixture timed out at " + root.phase)
  }
}
