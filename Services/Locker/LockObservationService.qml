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
  // For whatever a lock closes: true from the lock until an unlock is seen or
  // the session ends, also while the evidence is lost in between.
  readonly property bool held: _observed.hold.held
  readonly property var snapshot: _observed.snapshot
  readonly property var _facts: ({
                                   managedConfirmed: LockOwnerService.secure,
                                   managedState: LockOwnerService.state,
                                   hintQualified: Observation.hintQualified(NiriIpcStatus.isNiriSession, LockerService.observedSession),
                                   session: LockerService.observedSession,
                                   sessionEnded: LockerService.observedSessionEnded,
                                   hintAvailable: LockerService.lockedHintSample !== null,
                                   hintValue: LockerService.lockedHintSample?.locked === true,
                                   hintWitnessed: LockerService.lockedHintSample?.witnessed === true
                                 })
  // The snapshot and the hold depend on each other, so they change together.
  property var _observed: Observation.observe(Observation.noHold(), Observation.noFacts())

  on_FactsChanged: _observed = Observation.observe(_observed.hold, _facts)
}
