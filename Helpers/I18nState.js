.pragma library

// A null result is a terminal failure, after any startup fallbacks.
function nextTranslationState(current, result) {
  if (result === null && current.isLoaded)
    return current;

  return {
    isLoaded: true,
    version: current.version + 1,
    degraded: result === null,
    language: result === null ? "en" : result.language,
    localeCode: result === null ? "en" : result.localeCode,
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
