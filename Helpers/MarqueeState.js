.pragma library

// Values match NScrollText.ScrollMode and NScrollText.ScrollState.
var Never = 0;
var Always = 1;

var Idle = 0;
var Scrolling = 1;
var Resetting = 2;
var Waiting = 3;

// The next state after an event, from the current inputs only.
// event: "inputs" (policy, hover or visibility changed), "content" (new text or
// width, start over), "waited" (the wait ended), "reset" (back at the origin).
// inputs: mode, overflows, presented, hovered, forcedHover.
function nextState(state, event, inputs) {
  if (inputs.mode === Never || !inputs.overflows || !inputs.presented)
    return Idle;

  if (event === "content" || (event === "reset" && state === Resetting))
    state = Idle;

  // The pointer pauses Always and starts Hover. forcedHover only affects Hover.
  const always = inputs.mode === Always;
  const wanted = always ? !inputs.hovered : inputs.hovered || inputs.forcedHover;
  if (!wanted)
    return state === Scrolling || state === Resetting ? Resetting : Idle;
  if (!always)
    return Scrolling;
  if (event === "waited" && state === Waiting)
    return Scrolling;
  return state === Idle ? Waiting : state;
}
