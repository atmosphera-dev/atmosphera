pragma Singleton

import QtQuick
import Quickshell

// The clock the calendar case sets.
Singleton {
  property var now: new Date(2027, 0, 15, 12)
}
