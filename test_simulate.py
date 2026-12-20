import unittest
from decimal import Decimal as D

from simulate import simulate_day


def signal(direction="long", stamp=120, sweep=60):
    return dict(direction=direction, sweep=sweep, method="FVG",
                state="confirmed", history=[dict(time=stamp)])


def run(rows, trials=None, costs=(0, 0, 0), hold=30, cutoff=None):
    candles = [(100, 102, 98, 100), (101, 103, 99, 102)] + rows
    bars = [(60*i, D(h), D(l), D(c)) for i, (_, h, l, c) in enumerate(candles)]
    opens = {60*i: D(row[0]) for i, row in enumerate(candles)}
    return simulate_day(bars, opens, trials or [signal()], cutoff or len(bars)*60,
                        hold, *map(D, costs))


class Execution(unittest.TestCase):
    def test_next_open_and_two_r(self):
        trade = run([(100, 104, 99, 101)])[0][0]
        self.assertEqual((trade["entry"], trade["target"], trade["net_r"]), (100, 104, 2))

    def test_both_stop_first(self):
        for direction in ("long", "short"):
            trade = run([(100, 105, 95, 101)], [signal(direction)])[0][0]
            self.assertEqual((trade["reason"], trade["net_r"]), ("both_stop", -1))

    def test_short_target(self):
        trade = run([(100, 101, 96, 99)], [signal("short")])[0][0]
        self.assertEqual((trade["target"], trade["net_r"]), (96, 2))

    def test_gap_beyond_stop(self):
        trade = run([(100, 101, 99, 100), (96, 105, 95, 100)])[0][0]
        self.assertEqual((trade["reason"], trade["net_r"]), ("gap_stop", -2))

    def test_favorable_gap_capped(self):
        trade = run([(100, 101, 99, 100), (105, 106, 97, 100)])[0][0]
        self.assertEqual(trade["net_r"], 2)

    def test_invalid_open(self):
        self.assertEqual(run([(98, 104, 97, 99)])[1], {"invalid_levels": 1})

    def test_round_trip_costs(self):
        trade = run([(100, 104, 99, 101)], costs=(5, 2, 1))[0][0]
        self.assertEqual(trade["cost_r"], D("0.0714"))
        self.assertEqual(trade["net_r"], D("1.9286"))

    def test_bad_inputs(self):
        for fee in (-1, "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                run([], costs=(fee, 0, 0))

    def test_timeout_and_cutoff(self):
        rows = [(100, 101, 99, 101), (101, 105, 97, 100)]
        for opts in (dict(hold=1), dict(cutoff=180)):
            trade = run(rows, **opts)[0][0]
            self.assertEqual((trade["reason"], trade["net_r"]), ("timeout", D("0.5")))
        self.assertEqual(run(rows, cutoff=120)[1], {"closed": 1})

    def test_duplicates_overlap_and_reuse(self):
        trials = [signal(), signal(), signal(stamp=180), signal(stamp=240)]
        trades, reasons = run([(100, 101, 99, 100)] * 3, trials, hold=2)
        self.assertEqual(len(trades), 1)
        self.assertEqual(reasons, {"duplicate": 1, "overlap": 1, "repeat": 1})

    def test_conflicting_signals(self):
        self.assertEqual(run([(100, 101, 99, 100)], [signal(), signal("short")])[1],
                         {"conflict": 2})


class PinnedRegression(unittest.TestCase):
    def test_offline_reference_ledgers(self):
        import json
        from pathlib import Path
        from simulate import backtest

        root = Path("data")
        cases = [("sample_pins.json", 25, 15, "-7.330"),
                 ("extension_pins.json", 13, 7, "-1.420")]
        for filename, confirmations, count, net in cases:
            with self.subTest(filename=filename):
                pins = json.loads(Path(filename).read_text())
                if not all((root/name).exists() for sample in pins for name in sample["pins"]):
                    self.skipTest("local archive sample unavailable")
                result = backtest(root, pins, (20, 2, 3, 8, 9, 12), 30, 30, D(5), D(2), D(1))
                self.assertEqual(result["confirmations"], confirmations)
                self.assertEqual(result["trades"], count)
                self.assertEqual(round(result["net_r"], 3), D(net))
                for day in result["days"]:
                    previous = -1
                    for trade in day["trades"]:
                        self.assertGreater(trade["entry_time"], previous)
                        previous = trade["exit_bar_start"]
