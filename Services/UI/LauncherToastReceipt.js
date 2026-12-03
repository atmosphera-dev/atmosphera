.pragma library

function issue(output, current, dispatch, clock, warn) {
  if (!output || !current())
    return null;
  const deadline = clock() + 30000;
  let consumed = false;
  let warned = false;

  function eligible() {
    return !consumed && clock() < deadline && current();
  }

  function refuse() {
    if (!warned) {
      warned = true;
      warn();
    }
    return false;
  }

  function show(options) {
    if (!eligible())
      return refuse();
    consumed = true;
    // Delivery and action currentness are independent of the submission deadline.
    return dispatch(options, current, output);
  }

  return Object.freeze({ show });
}
