import shutil
import unittest
from datetime import date, datetime, timezone

import test_audit
from sessions import report, scan, windows

HOURS = (20, 2, 3, 8, 9, 12)


def day_bars(day):
    start = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    return [(start + 60 * i, 105, 95, 100) for i in range(1440)]


class SessionTests(unittest.TestCase):
    def test_dst(self):
        for day, minutes in [("2025-03-09", 360), ("2025-11-02", 420),
                             ("2025-11-03", 360)]:
            levels = scan(day_bars(day), HOURS)["levels"]
            self.assertEqual(levels["asia"]["minutes"], minutes)
            self.assertEqual(levels["london"]["minutes"], 300)

    def test_invalid_windows(self):
        with self.assertRaises(ValueError):
            windows((20, 2, 3, 10, 9, 12))

    def test_confirmation_and_no_repainting(self):
        bars = day_bars("2025-03-09")
        i = 13 * 60  # 09:00 EDT
        stamp = bars[i][0]
        bars[i-1] = (stamp - 60, 120, 80, 100)
        bars[i] = (stamp, 108, 94, 100)
        self.assertFalse(scan(bars[:i], HOURS)["sweeps"])
        early = scan(bars[:i+1], HOURS)
        self.assertEqual(len(early["sweeps"]), 4)
        for event in early["sweeps"]:
            self.assertEqual(event["confirmed_at_utc_seconds"], stamp + 60)
        bars[i+1] = (stamp + 60, 140, 70, 100)
        self.assertEqual(early, scan(bars, HOURS))

    def test_strict_reclaim_and_stop(self):
        bars = day_bars("2025-01-01")
        for i, close in [(840, 105), (841, 106), (1020, 100)]:
            bars[i] = (bars[i][0], 107, 96, close)
        self.assertFalse(scan(bars, HOURS)["sweeps"])


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_audit.DailyArchive()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.path = self.fixture.sample()
        self.args = (self.fixture.root, ["BTCUSDT"], date(2024, 12, 31),
                     date(2025, 1, 1), HOURS)

    def test_missing_first_day(self):
        with self.assertRaisesRegex(ValueError, "2024-12-31"):
            report(*self.args)

    def test_duplicate(self):
        other = self.fixture.root / "other"
        other.mkdir()
        shutil.copy(self.path, other)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            report(*self.args)

    def test_pinned_replay_and_revision(self):
        self.fixture.sample(old=True)
        result = report(*self.args)
        self.assertEqual(result["bars"], 2880)
        self.assertEqual(result, report(*self.args, result["pins"]))
        self.fixture.sample(change=lambda rows: rows[0].__setitem__(5, 2))
        with self.assertRaisesRegex(ValueError, "revised"):
            report(*self.args, result["pins"])

    def test_partial_pins(self):
        self.fixture.sample(old=True)
        with self.assertRaisesRegex(ValueError, "pin set"):
            report(*self.args, {})
