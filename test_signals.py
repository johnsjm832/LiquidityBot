import unittest

from signals import study, trace


def bars(*values):
    return [(i * 60, *row) for i, row in enumerate(values)]


UP = [(10, 8, 9), (14, 9, 12), (15, 12, 14)]
DOWN = [(15, 12, 14), (14, 9, 12), (10, 8, 9)]
RETEST = (15, 11, 14)


def states(values, direction="long", method="FVG", deadline=600):
    return [x["state"] for x in trace(bars(*values), direction, method, deadline)]


class Signals(unittest.TestCase):
    def test_long(self):
        self.assertEqual(states(UP + [RETEST]), ["formed", "confirmed"])

    def test_short(self):
        self.assertEqual(states(DOWN + [(11, 8, 9)], "short"), ["formed", "confirmed"])

    def test_inversion_needs_later_retest(self):
        self.assertEqual(states(DOWN + [RETEST, RETEST], method="IFVG"),
                         ["formed", "inverted", "confirmed"])

    def test_short_inversion_strict_break(self):
        self.assertEqual(states(UP + [(12, 8, 10)], "short", "IFVG"), ["formed"])
        self.assertEqual(states(UP + [(12, 8, 9), (11, 8, 9)], "short", "IFVG"),
                         ["formed", "inverted", "confirmed"])

    def test_first_touch_consumes_gap(self):
        self.assertEqual(states(UP + [(14, 11, 12), RETEST]), ["formed", "mitigated"])

    def test_far_edge_wins(self):
        self.assertEqual(states(UP + [(14, 9, 13)]), ["formed", "invalidated"])

    def test_expiry(self):
        self.assertEqual(states(UP + [RETEST], deadline=180), ["formed", "expired"])
        self.assertEqual(states(UP + [RETEST], deadline=240), ["formed", "confirmed"])

    def test_prefix_stability(self):
        data = bars(*DOWN, RETEST, RETEST, (100, 0, 1))
        full = list(trace(data, "long", "IFVG", 360))
        for i in range(len(data)+1):
            self.assertEqual(list(trace(data[:i], "long", "IFVG", 360)),
                             [e for e in full if e["time"] <= i*60])

    def test_group_and_conflict(self):
        batch = [dict(session=s, side="low", confirmed_at_utc_seconds=60)
                 for s in ("asia", "london")]
        data = bars(*UP, RETEST)
        trials = study(data, batch, 240, 30)
        self.assertEqual(len(trials), 2)
        self.assertEqual(trials[0]["history"], [dict(time=240, state="expired")])
        batch[1]["side"] = "high"
        self.assertEqual(study(data, batch, 240, 30)[0]["state"], "ambiguous")

    def test_last_minute_sweep(self):
        event = dict(session="asia", side="low", confirmed_at_utc_seconds=180)
        trials = study(bars(*UP, RETEST), [event], 180, 30)
        self.assertEqual([t["state"] for t in trials], ["expired", "expired"])


class Observations(unittest.TestCase):
    def test_signed_close_change_and_missing_future(self):
        from study import markouts
        data = bars((100, 99, 100), (101, 100, 101))
        trials = [dict(state="confirmed", history=[dict(time=60)], direction=d)
                  for d in ("long", "short")]
        trials.append(dict(state="expired"))
        self.assertEqual([x["gross_bps"] for x in markouts(trials, data, 1)], [100, -100])
        self.assertIsNone(markouts(trials, data, 2)[0]["gross_bps"])


class ReviewRegression(unittest.TestCase):
    def test_unfinished_window_does_not_expire(self):
        event = dict(session="asia", side="low", confirmed_at_utc_seconds=60)
        result = study(bars(*UP), [event], 600, 5)
        self.assertEqual([x["state"] for x in result], ["pending", "pending"])

    def test_repeat_can_conflict_with_new_side(self):
        from sessions import scan
        from test_sessions import day_bars, HOURS
        data = day_bars("2025-01-01")
        data[840] = (data[840][0], 108, 99, 100)
        data[841] = (data[841][0], 110, 90, 100)
        events = scan(data, HOURS)["sweeps"]
        self.assertEqual(len(events), 4)
        self.assertEqual(study(data, events, data[850][0], 5)[-1]["state"], "ambiguous")
