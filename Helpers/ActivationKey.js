.pragma library

// True for a fresh Space, Return or Enter press. The event is accepted either
// way, so a held key neither fires again nor reaches a handler further out.
function isActivation(event) {
  if ([Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter].indexOf(event.key) === -1)
    return false;
  event.accepted = true;
  return !event.isAutoRepeat;
}
