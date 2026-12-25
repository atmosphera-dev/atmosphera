import QtQuick
import Quickshell
import "../../../Helpers/I18nState.js" as I18nState
import "../../../Helpers/TranslationInterpolation.js" as TranslationInterpolation
import "../../../Helpers/WallpaperModelLabels.js" as WallpaperModelLabels

Scope {
  id: root

  property ListModel choices: ListModel {
    ListElement {
      key: "center"
      name: "Center"
      labelKey: "positions.center"
      uniform: 0
    }
    ListElement {
      key: "fit"
      name: "Fit"
      labelKey: "wallpaper.fill-modes.fit"
      uniform: 2
    }
  }

  function expect(ok, message) {
    if (!ok)
      throw new Error(message);
  }

  function checkPublication() {
    const pending = {
      isLoaded: false,
      version: 0
    };
    const english = {
      language: "en",
      localeCode: "en",
      translations: {
        greeting: "Hello"
      }
    };
    const french = {
      language: "fr",
      localeCode: "fr-CA",
      translations: {
        greeting: "Bonjour"
      }
    };
    const first = I18nState.nextTranslationState(pending, english);
    expect(first.isLoaded && !first.degraded && first.version === 1, "first dictionary makes I18n ready");
    expect(first.language === "en" && first.translations === english.translations && !pending.isLoaded, "first publication leaves prior state unchanged");

    const switched = I18nState.nextTranslationState(first, french);
    expect(switched.isLoaded && !switched.degraded && switched.version === first.version + 1, "later success advances version without dropping readiness");
    expect(switched.language === "fr" && switched.localeCode === "fr-CA" && switched.translations === french.translations, "publish language, locale and translations together");
    expect(first.language === "en" && first.translations === english.translations, "next publication does not mutate the former dictionary");
    expect(I18nState.nextTranslationState(switched, null) === switched, "later failure preserves the whole publication");

    const degraded = I18nState.nextTranslationState(pending, null);
    expect(degraded.isLoaded && degraded.degraded && !Object.keys(degraded.translations).length, "initial failure makes an explicit empty degraded dictionary available");
    expect(I18nState.nextTranslationState(degraded, null) === degraded, "another failure retains degraded startup state");
    expect(degraded.localeCode === "en" && I18nState.nextTranslationState(pending, null, "fr_CA").localeCode === "fr_CA", "degraded startup keeps the requested formatting locale");
    const recovered = I18nState.nextTranslationState(degraded, english);
    expect(recovered.isLoaded && !recovered.degraded && recovered.version === degraded.version + 1 && recovered.translations === english.translations, "first later success recovers from degradation");
  }

  function checkWallpaperLabels() {
    for (const labels of [["Centrer", "Ajuster"], ["Center", "Fit"]]) {
      const dictionary = {
        "positions.center": labels[0],
        "wallpaper.fill-modes.fit": labels[1]
      };
      WallpaperModelLabels.relabelRows(choices, key => dictionary[key]);
      expect(choices.count === 2, "switching languages must not append wallpaper rows");
      expect(choices.get(0).name === labels[0] && choices.get(1).name === labels[1], "both existing wallpaper rows get the new labels");
      expect(choices.get(0).key === "center" && choices.get(0).uniform === 0 && choices.get(1).key === "fit" && choices.get(1).uniform === 2, "relabeling preserves keys, order and uniforms");
    }
  }

  function checkStartupFallback() {
    expect(I18nState.startupFallback("zh-Hans-CN", true, "zh-CN") === "zh-CN", "first try the script-stripped file on a read failure");
    expect(I18nState.startupFallback("zh-CN", true, "zh-CN") === "zh", "then try the language-only file");
    expect(I18nState.startupFallback("zh", true, "zh") === "en", "last read fallback is English");
    expect(I18nState.startupFallback("zh-CN", false, "zh-CN") === "en", "parse failure falls directly back to English at startup");
  }

  function checkLanguageSelection() {
    const available = ["en", "fr", "ko-KR", "zh-CN"];
    const cases = [["en_AU", ["en-AU", "en"], "en", "en_AU"], ["fr_CA", ["fr-Latn-CA", "fr-CA"], "fr", "fr_CA"], ["zh_CN", ["zh-Hans-CN", "zh"], "zh-CN", "zh_CN"], ["el_GR", ["el-GR", "el"], "en", "el_GR"], ["el_GR", ["el-GR", "fr-FR"], "fr", "el_GR"], ["C", ["C"], "en", "en"], ["", [], "en", "en"]];
    for (const [name, tags, language, localeCode] of cases) {
      const found = I18nState.systemLanguage(name, tags, available);
      expect(found.language === language && found.localeCode === localeCode, `system ${name} selects ${JSON.stringify(found)}`);
    }
    const system = I18nState.systemLanguage("en_AU", ["en-AU"], available);
    expect(I18nState.requestedLanguage("", system, available) === system, "automatic is the whole system selection");
    const explicit = I18nState.requestedLanguage("en", system, available);
    expect(explicit.language === "en" && explicit.localeCode === "en", "explicit English keeps its own formatting");
    expect(I18nState.requestedLanguage("el", system, available) === null, "an unsupported preference selects nothing");
    expect(I18nState.stripScript("zh-Hans-CN") === "zh-CN" && I18nState.stripScript("en-GB") === "en-GB", "only the script subtag is removed");
  }

  function checkInterpolation() {
    const cases = [["{a} on {b}",
                    {
                      a: "$$ $& $` $'",
                      b: "{a}"
                    },
                    "$$ $& $` $' on {a}"], ["{a}{a} {missing}",
                                            {
                                              a: "é{missing}"
                                            },
                                            "é{missing}é{missing} {missing}"], ["{a}|{b}|{c}|{d}",
                                                                                {
                                                                                  a: "",
                                                                                  b: null,
                                                                                  c: undefined,
                                                                                  d: 0
                                                                                },
                                                                                "|null|undefined|0"], ["{a.b*} {toString}",
                                                                                                       {
                                                                                                         "a.b*": "x"
                                                                                                       },
                                                                                                       "x {toString}"], ["{a}", null, "{a}"], ["{a}", undefined, "{a}"]];
    for (const [template, values, expected] of cases) {
      const text = TranslationInterpolation.interpolate(template, values);
      expect(text === expected, `${template} gave ${text}`);
    }
  }

  function run() {
    try {
      checkPublication();
      checkStartupFallback();
      checkLanguageSelection();
      checkInterpolation();
      checkWallpaperLabels();
      console.log("I18N_UNITS: PASS (publication, degraded startup, selection, interpolation, wallpaper labels)");
      Qt.quit();
    } catch (error) {
      console.error("I18N_UNITS: FAIL", error);
      Qt.exit(1);
    }
  }

  Component.onCompleted: Qt.callLater(root.run)
}
