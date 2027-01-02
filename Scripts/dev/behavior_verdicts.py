"""What a run did decides its verdict. How long it took is kept beside it.

Measured times go into the receipts under names of their own, for whoever looks
into a slow run. Waiting deadlines and controls of an instrument are not
verdicts on the product and stay with their runners.
"""
import json


def gui_timing_checks(heartbeat):
    """What the heartbeat has to show for a GUI timing run to count: that it was measured at all."""
    return {'heartbeatObserved': heartbeat['ticks'] > 0}


def gui_timing_diagnostics(heartbeat, violations, max_busy_ms, max_heartbeat_lateness_ms):
    """Which of a run's times are above their reference values."""
    return {'busyReferenceMs': max_busy_ms, 'busyAboveReference': len(violations),
            'busyWorstMs': max((span['wallMs'] for span in violations), default=None),
            'heartbeatReferenceMs': max_heartbeat_lateness_ms, 'heartbeatWorstLateMs': heartbeat['worstLate'],
            'heartbeatAboveReference': heartbeat['worstLate'] > max_heartbeat_lateness_ms}


SCROLL_BEHAVIOR = ('moved', 'direct', 'idleWhileFingerRests', 'stopsAtRest',
                   'coastsAfterLift', 'nativeWheelIdle', 'clamped',
                   'reusesDelegates', 'hiddenUnloaded')


def scroll_behaves(case):
    """Direct input, rest without drift, and finger-only post-lift coasting."""
    return all(case[name] is True for name in SCROLL_BEHAVIOR) and (case.get('input') == 'finger' or case['noTrailingAnimation'] is True)


def scrollbar_baseline_matches(baseline, observed):
    """Retain, but identify, a failed drag reproduced by the supplied main run."""
    view = observed["view"]
    coord, origin = ("x", "originX") if view == "compact" else ("y", "originY")
    before, after = baseline["before"], baseline["after"]
    return (baseline["pass"] is False and before["view"] == after["view"] == view
            and abs(after["scroll"][coord] - after["scroll"][origin]) < .5
            and abs(before["scroll"][coord] - before["scroll"][origin]) < .5
            and abs(observed["scroll"][coord] - observed["scroll"][origin]) < .5)


def timer_firing(log):
    """The one GAME_TIMER fact of a run: its own timer fired once more than before the wait."""
    facts = [json.loads(line.split('GAME_TIMER ', 1)[1]) for line in log.splitlines() if 'GAME_TIMER ' in line]
    if len(facts) != 1:
        raise RuntimeError(f'expected one timer fact, found {facts}')
    fact = facts[0]
    if fact['fired'] != fact['firedBefore'] + 1:
        raise RuntimeError(f'the game changed without one firing of its timer: {fact}')
    return fact
