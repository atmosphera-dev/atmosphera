import QtQuick
import Quickshell

// Atmosphera's round logo in its own colors. It has the pixels for `size`: whoever
// animates its scale gives it the largest size and scales it down.
AtmoImage {
  required property real size

  implicitWidth: size
  implicitHeight: size
  source: Quickshell.shellDir + "/Assets/Logo/atmosphera-round.png"
}
