.pragma library

// Values match NColorPickerDialog.EditMode.
var R = 0;
var G = 1;
var B = 2;
var H = 3;
var S = 4;
var V = 5;

// Both arguments are QColor values. Their text form is the 8-bit color that is
// drawn, alpha included, whichever way the color was specified.
function sameColor(a, b) {
  return a.toString() === b.toString();
}

// The color picked at x, y (0 to 1, y upwards) of the field, whose fixed channel is
// the one being edited. hue is the hue to keep when the result has none; it is
// null where the picked color carries no hue axis.
function fieldEdit(mode, color, displayHue, x, y) {
  switch (mode) {
  case R:
    return {space: "rgb", channels: [color.r, x, y], hue: null};
  case G:
    return {space: "rgb", channels: [x, color.g, y], hue: null};
  case B:
    return {space: "rgb", channels: [x, y, color.b], hue: null};
  case H:
    return {space: "hsv", channels: [displayHue, x, y], hue: displayHue};
  case S:
    return {space: "hsv", channels: [x, color.hsvSaturation, y], hue: x};
  case V:
    return {space: "hsv", channels: [x, y, color.hsvValue], hue: x};
  }
  return null;
}
