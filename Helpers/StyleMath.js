.pragma library

// Pixel-perfect utility for centering content without subpixel positioning.
function pixelAlignCenter(containerSize, contentSize) {
  return Math.round((containerSize - contentSize) / 2);
}

// Preserve the historical odd-size rule, including for negative inputs.
function toOdd(n) {
  return Math.floor(n / 2) * 2 + 1;
}

// The scale follows the family that is drawn. The default family wins when both
// settings name the same one; every other family uses the fixed-font scale.
function fontScaleForFamily(family, defaultFamily, defaultScale, fixedScale) {
  return family === defaultFamily ? defaultScale : fixedScale;
}
