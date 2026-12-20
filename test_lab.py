import tempfile
import unittest
from unittest.mock import patch

from lab import D, Path, Policy, UNIVERSE, panel, replay, save, scenarios, uncertainty
from test_engine import BARS, DAY, once


class Experiment(unittest.TestCase):
    def test_calendar_guard(self):
        with patch.dict("lab.SPLITS", {"future": ("2026-06-01","2026-09-01")}):
            with self.assertRaisesRegex(ValueError, "reserved"):
                panel(Path("."),"future")

    def test_missing_and_duplicate(self):
        record = ("SPY",DAY,BARS)
        for data in ([record], [record,record]):
            with patch("lab.inputs",return_value=data), self.assertRaises(ValueError):
                panel(Path("."),"development")

    def test_blocks_and_no_observations(self):
        self.assertIsNone(uncertainty([]))
        self.assertEqual(uncertainty([D(0)]*30),[0,0])
        values = list(range(28))
        self.assertEqual(uncertainty(values),uncertainty(values))
        result = replay([(DAY,{"QQQ":BARS})],lambda *_: None,Policy())
        self.assertIsNone(result["stats"]["profit_factor"])
        self.assertEqual(result["stats"]["n"],0)

    def test_scenarios_and_reconciliation(self):
        data = [(DAY, {p:BARS for p in UNIVERSE})]
        results = {k:replay(data,once,v) for k,v in scenarios(Policy()).items()}
        base = results["base"]
        self.assertLess(results["double_cost"]["stats"]["net"],base["stats"]["net"])
        self.assertEqual(base["stats"]["end_equity"],10000+sum(x["net"] for x in base["ledger"]))
        self.assertGreater(base["stats"]["max_close_drawdown"],0)
        self.assertEqual(results["delayed"]["ledger"][0]["entry_time"],
                         base["ledger"][0]["entry_time"]+60)

    def test_censored_sessions(self):
        data = [(DAY,{"SPY":BARS[:10]})]
        self.assertEqual(replay(data,once,Policy())["stats"]["n"],1)
        self.assertEqual(replay(data,once,Policy(),True)["stats"]["n"],0)

    def test_reproducibility(self):
        with tempfile.TemporaryDirectory() as root:
            report = dict(results={"test":{"base":replay([(DAY,{"QQQ":BARS})],once,Policy())}})
            run = save(Path(root),report)
            self.assertEqual(run,save(Path(root),report))
            (run/"run.json").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                save(Path(root),report)
