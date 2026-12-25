.pragma library

// A null result is a terminal failure, after any startup fallbacks.
function nextTranslationState(current, result, failedLocaleCode) {
  if (result === null && current.isLoaded)
    return current;

  return {
    isLoaded: true,
    version: current.version + 1,
    degraded: result === null,
    language: result === null ? "en" : result.language,
    localeCode: result === null ? failedLocaleCode || "en" : result.localeCode,
    translations: result === null ? {} : result.translations
  };
}

function startupFallback(language, tryShorterCodes, strippedCode) {
  if (!tryShorterCodes)
    return "en";
  if (strippedCode !== language)
    return strippedCode;
  const shortCode = language.substring(0, 2);
  return shortCode !== language ? shortCode : "en";
}

// Strip 4-letter script subtags from a BCP 47 tag (e.g. "fr-Latn-FR" -> "fr-FR").
function stripScript(tag) {
  return tag.split("-").filter(part => !/^[A-Za-z]{4}$/.test(part)).join("-");
}

// Try each tag exactly, without its script, then by language only.
function matchLanguage(tags, available) {
  for (const tag of tags) {
    for (const candidate of [tag, stripScript(tag), tag.substring(0, 2)]) {
      if (available.includes(candidate))
        return candidate;
    }
  }
  return "en";
}

// The dictionary follows the UI languages; formatting keeps the full system locale.
function systemLanguage(localeName, uiLanguages, available) {
  return {
    language: matchLanguage(uiLanguages, available),
    localeCode: localeName && localeName !== "C" ? localeName : "en"
  };
}

// An empty preference means the system language. Unsupported ones select nothing.
function requestedLanguage(preference, system, available) {
  if (preference === "")
    return system;
  return available.includes(preference) ? {
    language: preference,
    localeCode: preference
  } : null;
}
