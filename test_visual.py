import unittest
from pathlib import Path
from visual import examples


class Replay(unittest.TestCase):
    def test_ledger(self):
        if not Path("data/iex").exists():
            self.skipTest("local bars absent")
        rows = examples(Path("data"))
        for symbol, count, total in [("QQQ",41,4.952),("SPY",34,-4.430),("BTC",30,-7.818)]:
            group = [r for r in rows if r["symbol"] == symbol]
            self.assertEqual(len(group),count)
            self.assertAlmostEqual(sum(r["net"] for r in group),total,places=3)
            for r in group:
                self.assertEqual(r["candles"][30][0],r["levels"][0])
                self.assertTrue(r["candles"][-1][2]<=r["levels"][3]<=r["candles"][-1][1])
