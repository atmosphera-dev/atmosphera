.pragma library

// Pixel-perfect utility for centering content without subpixel positioning.
function pixelAlignCenter(containerSize, contentSize) {
  return Math.round((containerSize - contentSize) / 2);
}

// Preserve the historical odd-size rule, including for negative inputs.
function toOdd(n) {
  return Math.floor(n / 2) * 2 + 1;
}
