pragma Singleton

import Quickshell
import "../../Helpers/LockObservation.js" as Observation
import qs.Services.Compositor
import qs.Services.Locker

// Read-only answer to "is the session locked?" for the rest of the shell.
// The preview is not a lock and is not an input. Nothing here feeds back into
// LockOwnerService or LockerService, which decide about locking themselves.
Singleton {
  id: root

  // False means no evidence of a lock; snapshot.state tells unlocked from unknown.
  readonly property bool active: snapshot.active
  readonly property var snapshot: Observation.project({
                                                        managedConfirmed: LockOwnerService.secure,
                                                        managedState: LockOwnerService.state,
                                                        hintQualified: Observation.hintQualified(NiriIpcStatus.isNiriSession, LockerService.observedSession, Quickshell.env("XDG_SESSION_ID") || ""),
                                                        hintAvailable: LockerService.lockedHintAvailable,
                                                        hintValue: LockerService.locked
                                                      })
}
