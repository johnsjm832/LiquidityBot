import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch
from core_data import start
from shadow import record, fetch


class Shadow(unittest.TestCase):
    day = date(2026,12,22)

    def bars(self):
        return [dict(t=datetime.fromtimestamp(start(self.day)+i*60,timezone.utc).isoformat(),
                     o=100,h=101,l=99,c=101,v=i+1,vw=100) for i in range(60)]

    def test_simulation_and_pass(self):
        bars = self.bars()
        row = record(self.day,dict(bars=bars))
        self.assertEqual(row['levels'][:3],[100,102,99])
        for b in bars:
            b['v'] = 10
        self.assertEqual(record(self.day,dict(bars=bars))['levels'],[])

    def test_missing_minutes(self):
        bars = self.bars()
        del bars[36]
        self.assertIn('incomplete_horizon',record(self.day,dict(bars=bars))['decision'])
        self.assertFalse(record(self.day,dict(bars=bars[1:]))['candles'])

    @patch.dict('os.environ', APCA_PAPER_KEY='test', APCA_PAPER_SECRET='test')
    @patch('shadow.build_opener')
    @patch('shadow.json.load')
    def test_only_get(self,load,opener):
        load.side_effect = [dict(status='ACTIVE',trading_blocked=False),[],[],dict(symbol='QQQ',bars=self.bars())]
        fetch(date(2020,1,2))
        requests = [c.args[0] for c in opener.return_value.open.call_args_list]
        self.assertEqual([r.get_method() for r in requests],['GET']*4)
        self.assertEqual([r.host for r in requests],['paper-api.alpaca.markets']*3+['data.alpaca.markets'])
