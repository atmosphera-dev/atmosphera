// Signed input distance. Gesture phase, not device or pixel availability,
// distinguishes finger input from a discrete wheel.
function distance(event, settings) {
  var pixels = settings.horizontal && event.pixelDelta.x !== 0 ? event.pixelDelta.x : event.pixelDelta.y;
  var angle = settings.horizontal && event.angleDelta.x !== 0 ? event.angleDelta.x : event.angleDelta.y;
  var finger = event.phase !== 0;
  var delta = finger && pixels !== 0 ? pixels : angle / 120 * settings.notchDistance;
  return delta * (finger ? settings.fingerDistance : 1);
}

// Preserve the newest reference at least 100 ms before the last sample.
// Its distance predates the measured interval and is not part of the speed.
function velocitySamples(samples) {
  if (samples.length < 2)
    return samples;
  var cutoff = samples[samples.length - 1].time - 100;
  var reference = 0;
  for (var i = samples.length - 2; i >= 0; i--) {
    if (samples[i].time <= cutoff) {
      reference = i;
      break;
    }
  }
  return samples.slice(reference);
}

function coastVelocity(samples, rested) {
  if (samples.length < 2 || rested)
    return 0;
  var recent = velocitySamples(samples);
  var seconds = Math.max(50, recent[recent.length - 1].time - recent[0].time) / 1000;
  return recent.slice(1).reduce((sum, sample) => sum + sample.distance, 0) / seconds;
}

function coastStep(velocity, seconds) {
  if (Math.abs(velocity) < 20)
    return {distance: 0, velocity: 0};
  var decay = Math.exp(-Math.max(0, seconds) / .325);
  var next = velocity * decay;
  return {distance: velocity * .325 * (1 - decay), velocity: Math.abs(next) < 20 ? 0 : next};
}

// One buffered line on either side of the visible lines, in either view axis.
function shownRange(offset, extent, cellExtent, perLine, count) {
  if (count <= 0 || cellExtent <= 0 || extent <= 0 || perLine <= 0)
    return {first: 0, last: -1};
  var firstLine = Math.max(0, Math.floor(Math.max(0, offset) / cellExtent) - 1);
  var lastLine = Math.ceil((Math.max(0, offset) + extent) / cellExtent);
  return {first: Math.min(count, firstLine * perLine), last: Math.min(count - 1, (lastLine + 1) * perLine - 1)};
}
