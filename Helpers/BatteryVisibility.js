.pragma library

// Two separate choices: hide a battery that is missing, and hide one that is
// fully charged. Either can hide the widget on its own.
function shouldShow(ready, charged, hideMissing, hideIdle) {
  return (!hideMissing || ready) && (!hideIdle || !charged);
}
