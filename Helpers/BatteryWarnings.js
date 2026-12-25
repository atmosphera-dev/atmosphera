.pragma library

// Which warnings were shown since the battery last left that range.
function afterReading(shown, percentage, charging, charged, warning, critical) {
  const recovered = charging || charged || percentage > warning;
  return {
    low: !recovered && !!shown?.low,
    critical: !recovered && percentage <= critical && !!shown?.critical
  };
}

function record(shown, level) {
  return Object.assign({}, shown, { [level]: true });
}
