.pragma library

function matchesRows(rows, paths) {
  return rows.length === paths.length && rows.every((row, index) => row.path === paths[index]);
}

function captureReady(image, path, motion, frame, previousFrame, captured, warningReady) {
  if (!image || image.imagePath !== path)
    return false;
  if (motion)
    return image.status === 1 && captured < 11 && frame >= 0 && frame !== previousFrame;
  return captured === 0 && (image.status === 1 || (image.status === 3 && warningReady));
}
