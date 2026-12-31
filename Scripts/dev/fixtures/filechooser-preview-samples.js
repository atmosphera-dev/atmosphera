.pragma library

function needsSample(samples, growing) {
  var last = samples.length ? samples[samples.length - 1] : null;
  return growing || !last || last.growing || last.state !== "ready";
}


function pixelFrame(renderer, target) {
  return renderer ? renderer.mapToItem(target, 0, 0, renderer.width, renderer.height) : null;
}
