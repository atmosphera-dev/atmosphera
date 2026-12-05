.pragma library

function resolveColorKey(palette, key) {
  switch (key) {
  case "primary":
    return palette.mPrimary;
  case "secondary":
    return palette.mSecondary;
  case "tertiary":
    return palette.mTertiary;
  case "standout":
    return palette.mStandout;
  case "error":
    return palette.mError;
  default:
    return palette.mOnSurface;
  }
}

function resolveOnColorKey(palette, key) {
  switch (key) {
  case "primary":
    return palette.mOnPrimary;
  case "secondary":
    return palette.mOnSecondary;
  case "tertiary":
    return palette.mOnTertiary;
  case "standout":
    return palette.mOnStandout;
  case "error":
    return palette.mOnError;
  default:
    return palette.mSurface;
  }
}

function resolveColorKeyOptional(palette, key) {
  switch (key) {
  case "primary":
  case "secondary":
  case "tertiary":
  case "standout":
  case "error":
    return resolveColorKey(palette, key);
  default:
    return "transparent";
  }
}

function freezeColorKeyModel(model) {
  return Object.freeze(model.map(row => Object.freeze({ key: row.key, name: row.name })));
}
