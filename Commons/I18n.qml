pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../Helpers/I18nState.js" as I18nState
import "../Helpers/TranslationInterpolation.js" as TranslationInterpolation
import qs.Commons

Singleton {
  id: root

  property var _translationState: ({
                                     isLoaded: false,
                                     version: 0,
                                     degraded: false,
                                     language: "",
                                     localeCode: "",
                                     translations: {}
                                   })
  property bool _isLoaded: false
  readonly property bool isLoaded: _isLoaded
  readonly property int translationVersion: _translationState.version
  readonly property bool degraded: _translationState.degraded
  readonly property string publishedLanguage: _translationState.language
  readonly property var translations: _translationState.translations
  readonly property string fullLocaleCode: _translationState.localeCode // Preserves regional locale variants
  readonly property var locale: fullLocaleCode ? Qt.locale(fullLocaleCode) : Qt.locale()

  // The plugin translation loader still follows the requested language.
  property string langCode: ""
  property string _requestedLocaleCode: ""
  property string systemDetectedLangCode: ""
  property string systemDetectedLocaleCode: ""
  property var fallbackTranslations: ({})

  // Static list of available translations — update when adding/removing translation files
  property var availableLanguages: ["en", "en-GB", "cs", "de", "es", "fr", "hu", "it", "ja", "ko-KR", "ku", "nl", "nn-HN", "nn-NO", "pl", "pt", "ro", "ru", "sv", "tr", "uk-UA", "vi", "zh-CN", "zh-TW"]

  // Default date format per language (used by lock screen, etc.)
  readonly property var dateFormats: ({
                                        "cs": "dddd d. MMMM",
                                        "de": "dddd, d. MMMM",
                                        "en": "dddd, MMMM d",
                                        "es": "dddd, d 'de' MMMM",
                                        "fr": "dddd d MMMM",
                                        "hu": "MMMM d., dddd",
                                        "it": "dddd d MMMM",
                                        "ja": "yyyy年M月d日 dddd",
                                        "ko": "yyyy년 M월 d일 dddd",
                                        "ku": "dddd, dê MMMM",
                                        "nl": "dddd d MMMM",
                                        "nn": "dddd d. MMMM",
                                        "pl": "dddd, d MMMM",
                                        "pt": "dddd, d 'de' MMMM",
                                        "ro": "dddd, d MMMM",
                                        "ru": "dddd, d MMMM",
                                        "sv": "dddd d MMMM",
                                        "tr": "dddd, d MMMM",
                                        "uk": "dddd, d MMMM",
                                        "vi": "dddd, d 'tháng' M",
                                        "zh": "yyyy年M月d日 dddd"
                                      })

  // Signals for reactive updates
  signal languageChanged(string newLanguage)
  signal translationsLoaded

  // FileView to load translation files
  property FileView translationFile: FileView {
    id: fileView
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      let data;
      try {
        data = JSON.parse(text());
        if (!data || typeof data !== "object" || Array.isArray(data))
          throw new Error("expected a translation object");
      } catch (e) {
        root.translationFailed(`parse error: ${e}`, false);
        return;
      }
      root.publishTranslations({
                                 language: root.langCode,
                                 localeCode: root._requestedLocaleCode,
                                 translations: data
                               });
      Logger.i("I18n", `Loaded translations for "${root.publishedLanguage}"`);

      // Load English per-key fallback for non-English languages after the main file succeeds.
      if (root.publishedLanguage !== "en")
        fallbackFileView.path = `file://${Quickshell.shellDir}/Assets/Translations/en.json`;
    }
    onLoadFailed: function (error) {
      root.translationFailed(`read error: ${error}`, true);
    }
  }

  // FileView to load fallback translation files
  property FileView fallbackTranslationFile: FileView {
    id: fallbackFileView
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
      try {
        var data = JSON.parse(text());
        root.fallbackTranslations = data;
        Logger.d("I18n", `Loaded english fallback translations`);
      } catch (e) {
        Logger.e("I18n", `Failed to parse fallback translation file: ${e}`);
      }
    }
    onLoadFailed: function (error) {
      Logger.e("I18n", `Failed to load fallback translation file: ${error}`);
    }
  }

  // Correct language when settings finish loading from disk (or user changes it)
  Connections {
    target: Settings.data.general
    function onLanguageChanged() {
      const request = root.preferredLanguage();
      if (request?.language)
        root.setLanguage(request.language, request.localeCode);
    }
  }

  Component.onCompleted: {
    Logger.i("I18n", "Service started");

    const system = I18nState.systemLanguage(Qt.locale().name, Qt.locale().uiLanguages, availableLanguages);
    systemDetectedLangCode = system.language;
    systemDetectedLocaleCode = system.localeCode;
    const request = preferredLanguage() ?? system;
    langCode = request.language;
    _requestedLocaleCode = request.localeCode;
    Logger.i("I18n", `Loading "${langCode}" (locale: "${_requestedLocaleCode}")`);
    loadTranslations();
  }

  // The saved preference, or the system language when it is automatic.
  function preferredLanguage() {
    return I18nState.requestedLanguage(Settings.data.general.language, {
                                         language: systemDetectedLangCode,
                                         localeCode: systemDetectedLocaleCode
                                       }, availableLanguages);
  }

  function dateFormat() {
    var lang = publishedLanguage.split("-")[0];
    return dateFormats[lang] || "dddd, d MMMM";
  }

  // -------------------------------------------
  function setLanguage(newLangCode, fullLocale) {
    if (typeof fullLocale === "undefined") {
      fullLocale = newLangCode;
    }

    if (!availableLanguages.includes(newLangCode)) {
      Logger.w("I18n", `Language "${newLangCode}" is not available`);
      return;
    }
    if (newLangCode === langCode && fullLocale === _requestedLocaleCode)
      return;
    const languageDiffers = newLangCode !== langCode;
    langCode = newLangCode;
    _requestedLocaleCode = fullLocale;
    Logger.i("I18n", `Language set to "${langCode}" with locale "${fullLocale}"`);
    if (languageDiffers) {
      languageChanged(langCode);
      loadTranslations();
    } else if (isLoaded && !degraded && publishedLanguage === langCode) {
      // Same dictionary, different regional formatting: nothing to read again.
      publishTranslations({
                            language: langCode,
                            localeCode: fullLocale,
                            translations: translations
                          });
    }
  }

  // -------------------------------------------
  function loadTranslations() {
    if (langCode === "")
      return;
    const filePath = `file://${Quickshell.shellDir}/Assets/Translations/${langCode}.json`;
    fileView.path = filePath;
  }

  function publishTranslations(result) {
    const next = I18nState.nextTranslationState(_translationState, result, _requestedLocaleCode);
    if (next !== _translationState) {
      _translationState = next;
      // Notify startup consumers only after the dictionary and its metadata are published.
      _isLoaded = next.isLoaded;
      translationsLoaded();
    }
  }

  function translationFailed(reason, tryShorterCodes) {
    if (!isLoaded && langCode !== "en") {
      const next = I18nState.startupFallback(langCode, tryShorterCodes, I18nState.stripScript(langCode));
      Logger.d("I18n", `Failed to load translations for "${langCode}" (${reason}), trying "${next}"`);
      langCode = next;
      // Changing the FileView path inside its completion handler does not retrigger it reliably.
      Qt.callLater(loadTranslations);
      return;
    }

    Logger.e("I18n", `Failed to load translations for "${langCode}" (${reason})`);
    publishTranslations(null);
  }

  // -------------------------------------------
  // Check if a translation exists
  function hasTranslation(key) {
    if (!isLoaded)
      return false;

    const keys = key.split(".");
    var value = translations;

    for (var i = 0; i < keys.length; i++) {
      if (value && typeof value === "object" && keys[i] in value) {
        value = value[keys[i]];
      } else {
        return false;
      }
    }

    return typeof value === "string";
  }

  // -------------------------------------------
  // Get all translation keys (useful for debugging)
  function getAllKeys(obj, prefix) {
    if (typeof obj === "undefined")
      obj = translations;
    if (typeof prefix === "undefined")
      prefix = "";

    var keys = [];
    for (var key in (obj || {})) {
      const value = obj[key];
      const fullKey = prefix ? `${prefix}.${key}` : key;
      if (typeof value === "object" && value !== null) {
        keys = keys.concat(getAllKeys(value, fullKey));
      } else if (typeof value === "string") {
        keys.push(fullKey);
      }
    }
    return keys;
  }

  // -------------------------------------------
  // Reload translations (useful for development)
  function reload() {
    Logger.d("I18n", "Reloading translations");
    fileView.reload();
  }

  // -------------------------------------------
  // Main translation function
  function tr(key, interpolations) {
    if (typeof interpolations === "undefined")
      interpolations = {};

    const state = _translationState;
    if (!state.isLoaded) {
      //Logger.d("I18n", "Translations not loaded yet")
      return key;
    }

    // Navigate nested keys (e.g., "menu.file.open")
    const keys = key.split(".");

    // Look-up translation in the active language
    var value = state.translations;
    var notFound = false;
    for (var i = 0; i < keys.length; i++) {
      if (value && typeof value === "object" && keys[i] in value) {
        value = value[keys[i]];
      } else {
        Logger.d("I18n", `Translation key "${key}" not found at part "${keys[i]}"`);
        Logger.d("I18n", `Available keys: ${Object.keys(value || {}).join(", ")}`);
        notFound = true;
        break;
      }
    }

    // Fallback to english if not found
    if (notFound && availableLanguages.includes("en") && state.language !== "en") {
      value = fallbackTranslations;
      for (var i = 0; i < keys.length; i++) {
        if (value && typeof value === "object" && keys[i] in value) {
          value = value[keys[i]];
        } else {
          // Indicate this key does not even exists in the english fallback
          return `!!${key}!!`;
        }
      }
    } else if (notFound) {
      // No fallback available
      return `!!${key}!!`;
    }

    if (typeof value !== "string") {
      Logger.d("I18n", `Translation key "${key}" is not a string`);
      return key;
    }

    // Handle interpolations (e.g., "Hello {name}!")
    return TranslationInterpolation.interpolate(value, interpolations);
  }

  // -------------------------------------------
  // Plural translation function
  function trp(key, count, interpolations) {
    if (typeof interpolations === "undefined") {
      interpolations = {};
    }

    // Use key for singular, key-plural for plural
    const realKey = count === 1 ? key : `${key}-plural`;

    // Merge interpolations with count
    var finalInterpolations = {
      "count": count
    };
    for (var prop in interpolations) {
      finalInterpolations[prop] = interpolations[prop];
    }

    return tr(realKey, finalInterpolations);
  }
}
