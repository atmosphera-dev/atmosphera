.pragma library
.import QtQuick 2.15 as Quick

function layerOpacity(index, front, displayedPath, progress) {
  return index === front ? (displayedPath ? 1 : 0) : progress;
}

function candidateOutcome(index, pending, candidateGeneration, generation, solid, transitioning, status) {
  if (pending !== index || candidateGeneration !== generation || solid || transitioning)
    return "";
  if (status === Quick.Image.Ready)
    return "ready";
  return status === Quick.Image.Error ? "error" : "";
}

function settleCandidate(outcome, pictureChange, ready, reject, reconcileFill) {
  if (outcome === "ready") {
    ready();
  } else if (outcome === "error") {
    reject();
    // A failed picture leaves the front layer on its old fill preference.
    // A failed fill-only reload must not schedule itself again.
    if (pictureChange)
      reconcileFill();
  }
}

function presentCandidate(animate, start, promote) {
  if (animate)
    start();
  else
    promote(true);
}

function canAcknowledge(synchronized, currentFence, fence, generation, acknowledgmentGeneration) {
  return synchronized && currentFence === fence && generation === acknowledgmentGeneration;
}

function promotedPath(pictureChange, requestedPath, displayedPath) {
  return pictureChange ? requestedPath : displayedPath;
}

function pictureAcknowledgment(acknowledge, pictureChange, generation, path, solid, output) {
  return acknowledge && pictureChange ? {generation: generation, path: path, output: solid ? "" : output} : null;
}

function loadImageCandidate(image, source, width, height, scale, normalize) {
  image.normalize = normalize;
  image.sourceSize = Qt.size(Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale)));
  image.source = source;
  image.active = true;
}

function imageFill(fill) {
  switch (fill) {
  case "fit":
    return Quick.Image.PreserveAspectFit;
  case "stretch":
    return Quick.Image.Stretch;
  case "center":
    return Quick.Image.Pad;
  case "repeat":
    return Quick.Image.Tile;
  default:
    return Quick.Image.PreserveAspectCrop;
  }
}

function bandExtent(solid, extent, paintedExtent) {
  return solid ? 0 : Math.max(0, (extent - paintedExtent) / 2);
}

function resetLayer(layer, picture) {
  picture.active = false;
  picture.source = "";
  layer.solid = false;
}

function toggleTransition(selected, transition, enabled) {
  const choices = Array.from(selected);
  if (!enabled) {
    function keepOther(choice) { return choice !== transition; }
    return choices.filter(keepOther);
  }
  if (!choices.includes(transition))
    choices.push(transition);
  return choices;
}

function stagePicture(source, selected, startup, skipStartup, isSolidSource, stage, random) {
  const choice = selected?.length ? selected[Math.floor(random() * selected.length)] : "none";
  const fade = choice !== "none" && !(startup && skipStartup);
  stage(source, isSolidSource(source), fade, true);
}

function applyFillMode(state, nextLayer, currentLayer, stage) {
  // Promotion reconciles preference changes that arrived during a fade.
  if (state.transitioning)
    return;
  if (state.pending >= 0) {
    if (!nextLayer.solid)
      nextLayer.fillMode = state.fillMode;
    return;
  }
  // A debounced picture change will start with the latest fill mode.
  if (state.transitioningToOriginalPath || !state.displayedPath || currentLayer.solid || currentLayer.fillMode === state.fillMode)
    return;
  // Reload in the back layer without animating or acknowledging a picture.
  stage(currentLayer.image.source, false, false, false);
}
