import unittest
from pathlib import Path

from core_data import UNIVERSE, EXPERIMENTAL
from lab import Policy, replay
from spcx import audit, panel
from strategies import contextual
from test_engine import BARS, DAY, once


class SpaceX(unittest.TestCase):
    def test_scope(self):
        self.assertEqual(UNIVERSE + EXPERIMENTAL, ("QQQ","SPY","BTC","SPCX"))
        self.assertIsNone(contextual("SPCX",BARS[:30]))

    def test_separate_account(self):
        sample = [(DAY,{"SPCX":BARS})]
        result = replay(sample,once,Policy())
        self.assertEqual(result["stats"]["symbols"]["SPCX"]["n"],1)
        with self.assertRaises(ValueError):
            replay(sample+[(DAY,{"SPY":BARS})],once,Policy())
        with self.assertRaises(ValueError):
            replay([(DAY,{"SPCX":BARS,"BTC":BARS})],once,Policy())

    def test_local_coverage(self):
        if not Path("data/spcx").exists():
            self.skipTest("local pilot data absent")
        self.assertEqual(audit()["missing"],1)
        self.assertEqual(len(panel()),76)
