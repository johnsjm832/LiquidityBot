import tempfile
import unittest
from pathlib import Path

from crypto_screen import BAR, Candle, bp
from research_lab.compare import compare, expanding, run
from flex import reclaim


class Replay(unittest.TestCase):
    def setUp(self):
        flat = Candle(100,101,99,100,1)
        self.data = {i*BAR:flat for i in range(16)}
        self.data[5*BAR] = Candle(106,109,103,108,4)
        self.data[9*BAR] = Candle(109,110,108,110,10)
        for i, price in [(10,101),(11,102),(14,98),(15,97)]:
            self.data[i*BAR] = flat._replace(o=price,h=price+1,l=price-1,c=price)

    def test_same_slots_and_costs(self):
        sample = compare(self.data, 'SOL-USD', 0, 16*BAR)
        a,b = sample['baseline'],sample['challenger']
        self.assertEqual((sample['eligible'],sample['excluded'],a['n'],b['n']), (5,0,2,1))
        self.assertAlmostEqual(a['bp_per_opportunity']['net20'], (100+bp(101,98))/2-20, places=4)
        self.assertEqual(b['bp_per_opportunity'],dict(net20=40,net40=30,delayed20=90))
        self.assertFalse(expanding([self.data[0]]*6))

    def test_overlap_and_idle_slots(self):
        self.data[5*BAR] = Candle(102,103,101,103,4)
        self.data[6*BAR] = Candle(100,105,98,104,5)
        sample = compare(self.data, 'SOL-USD', 0, 13*BAR)
        self.assertEqual(sample['baseline']['n'],1)
        self.assertEqual(sample['challenger']['n'],0)
        self.assertEqual(sample['challenger']['bp_per_opportunity']['net20'],0)

    def test_gaps_splits_and_no_events(self):
        del self.data[6*BAR]
        sample = compare(self.data,'SOL-USD',0,16*BAR)
        self.assertEqual((sample['eligible'],sample['excluded']), (0,5))
        self.assertIsNone(sample['baseline']['bp_per_opportunity'])
        self.assertEqual(compare(self.data,'SOL-USD',BAR,12*BAR)['baseline']['n'],0)

    def test_future_prices_only_affect_returns(self):
        def replay():
            return compare(self.data,'SOL-USD',0,12*BAR)['challenger']
        before = replay()
        self.data[10*BAR] = Candle(120,121,119,120,1)
        after = replay()
        self.assertEqual(before['rules'],after['rules'])
        self.assertNotEqual(before['bp_per_opportunity'],after['bp_per_opportunity'])

    def test_tao_and_zec(self):
        self.assertIsNone(compare(self.data,'ZEC-USD',0,16*BAR)['challenger'])
        self.data[5*BAR] = Candle(99,103,98,102,4)
        sample = compare(self.data,'TAO-USD',0,12*BAR)
        self.assertEqual(sample['challenger']['rules'],{'reclaim':1})

    def test_reclaim_decimal_boundaries(self):
        # Five equal ranges of 0.89. A binary float sum can exceed 184.94.
        base = Candle(184.40,184.94,184.05,184.35,1)
        trigger = Candle(184.35,185,184.2725,184.57,1)
        shifted = base._replace(h=184.96,l=184.07)
        bars = [base,shifted,shifted,shifted,base,trigger]
        self.assertTrue(reclaim(bars))
        self.assertFalse(reclaim(bars[:-1]+[trigger._replace(l=184.27250001)]))
        self.assertFalse(reclaim(bars[:4]+[base._replace(h=184.93999999),trigger]))
        self.assertFalse(reclaim(bars[:-1]+[trigger._replace(o=184.57)]))
        self.assertFalse(reclaim(bars[:-1]+[Candle(184,184.5,183.9,184.05,1)]))

    def test_reject_unpinned_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'BTC-USD.csv').write_text('unverified')
            with self.assertRaisesRegex(ValueError,'BTC-USD'):
                run(root)
