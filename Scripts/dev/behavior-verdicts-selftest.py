#!/usr/bin/env python3
"""Slow runs that behave pass, and fast ones that don't fail."""
import json
import unittest

from behavior_verdicts import SCROLL_BEHAVIOR, gui_timing_checks, gui_timing_diagnostics, scroll_behaves, scrollbar_baseline_matches, timer_firing


def fact(before, fired, elapsed):
    return 'INFO qml: GAME_TIMER ' + json.dumps(dict(firedBefore=before, fired=fired, elapsedMs=elapsed))


class BehaviorVerdicts(unittest.TestCase):
    def test_scrollbar_waiver_requires_the_same_failed_main_case(self):
        for view in ("grid", "compact", "list"):
            state = dict(view=view, scroll=dict(x=50, originX=50, y=70, originY=70))
            baseline = dict(before=state, after=state, **{"pass": False})
            self.assertTrue(scrollbar_baseline_matches(baseline, state))
            self.assertFalse(scrollbar_baseline_matches(dict(baseline, **{"pass": True}), state))
            self.assertFalse(scrollbar_baseline_matches(baseline, dict(state, view="other")))
            coord = "x" if view == "compact" else "y"
            moved = dict(state, scroll=dict(state["scroll"], **{coord: 100}))
            self.assertFalse(scrollbar_baseline_matches(baseline, moved))
    def test_gui_times_are_no_checks(self):
        for late, violations in ((2, []), (900, [dict(wallMs=80), dict(wallMs=412.5)])):
            heartbeat = dict(ticks=5, worstLate=late)
            self.assertEqual(gui_timing_checks(heartbeat), dict(heartbeatObserved=True))
            seen = gui_timing_diagnostics(heartbeat, violations, 16, 16)
            self.assertEqual((seen['busyAboveReference'], seen['busyWorstMs'], seen['heartbeatAboveReference']),
                             (len(violations), 412.5 if violations else None, bool(violations)))
        self.assertEqual(gui_timing_checks(dict(ticks=0, worstLate=0)), dict(heartbeatObserved=False))

    def test_scrolling_is_judged_by_what_moved(self):
        case = dict(dict.fromkeys(SCROLL_BEHAVIOR, True), noTrailingAnimation=True)
        for extra in (0, 500):
            self.assertTrue(scroll_behaves(dict(case, scrollGuiCpuExtraMaxMs=extra)))
        for name in SCROLL_BEHAVIOR:
            with self.subTest(name):
                self.assertFalse(scroll_behaves(dict(case, scrollGuiCpuExtraMaxMs=0, **{name: False})))
        with self.assertRaises(KeyError):
            scroll_behaves(dict(scrollGuiCpuExtraMaxMs=0))
        self.assertTrue(scroll_behaves(dict(case, input="finger", noTrailingAnimation=False)))
        self.assertFalse(scroll_behaves(dict(case, input="wheel", noTrailingAnimation=False)))

    def test_a_timer_counts_when_it_fired(self):
        for elapsed in (29000, 90000):
            self.assertEqual(timer_firing('other\n' + fact(0, 1, elapsed) + '\n')['elapsedMs'], elapsed)
        for log in ('', fact(0, 0, 30000), fact(1, 1, 30000), fact(0, 2, 30000), fact(0, 1, 30000) + '\n' + fact(1, 2, 30000)):
            with self.subTest(log), self.assertRaises(RuntimeError):
                timer_firing(log)


if __name__ == '__main__':
    unittest.main(verbosity=2)
