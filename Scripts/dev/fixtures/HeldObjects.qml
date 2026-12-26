import QtQuick
import "../../../Helpers/ObjectsInUse.js" as ObjectsInUse

// What the shell's own script holds. A script has one copy per import address, so
// a fixture can only see it from a file of the shell, like this one.
QtObject {
  function count(): int {
    return ObjectsInUse.held.size;
  }

  // These objects and no other
  function are(objects: var): bool {
    return ObjectsInUse.held.size === objects.length && objects.every(object => ObjectsInUse.held.has(object));
  }
}
