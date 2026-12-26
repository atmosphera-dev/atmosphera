import QtQuick
import "../../../Helpers/InputGuards.js" as InputGuards

// What the guards' own script holds. A script has one copy per import address, so
// a fixture can only see it from a file of the shell, like this one.
QtObject {
  function count(): int {
    return InputGuards.held.size;
  }

  // These guards and no other
  function are(guards: var): bool {
    return InputGuards.held.size === guards.length && guards.every(guard => InputGuards.held.has(guard));
  }
}
