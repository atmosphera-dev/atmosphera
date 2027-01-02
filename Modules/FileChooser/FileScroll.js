// Signed input distance. Gesture phase, not device or pixel availability,
// distinguishes finger input from a discrete wheel.
function distance(event, settings) {
  var pixels = settings.horizontal && event.pixelDelta.x !== 0 ? event.pixelDelta.x : event.pixelDelta.y;
  var angle = settings.horizontal && event.angleDelta.x !== 0 ? event.angleDelta.x : event.angleDelta.y;
  var finger = event.phase !== 0;
  var delta = finger && pixels !== 0 ? pixels : angle / 120 * settings.notchDistance;
  return delta * (finger ? settings.fingerDistance : 1);
}

function coastVelocity(samples, now) {
  if (samples.length < 2 || now - samples[samples.length - 1].time > 50)
    return 0;
  var recent = samples.filter(sample => sample.time >= now - 100);
  var seconds = Math.max(50, Math.min(100, now - samples[0].time)) / 1000;
  return recent.reduce((sum, sample) => sum + sample.distance, 0) / seconds;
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
