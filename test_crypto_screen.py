import json
import tempfile
import unittest
from pathlib import Path

import crypto_screen as s


class Screen(unittest.TestCase):
    def test_rules(self):
        bar = s.Candle(10, 11, 9, 10, 4)
        up = s.Candle(10, 13, 10, 12, 5)
        self.assertTrue(s.signals([bar]*5 + [up])['momentum'])
        self.assertFalse(s.signals([bar]*5 + [up._replace(v=4)])['momentum'])
        self.assertTrue(s.signals([bar]*4 + [up, up])['retest'])
        self.assertFalse(s.signals([bar]*5 + [up])['retest'])
        down = s.Candle(10, 10, 8, 9.5, 4)
        self.assertTrue(s.signals([bar]*5 + [down])['sweep'])
        self.assertFalse(s.signals([bar]*5 + [down._replace(c=9)])['sweep'])
        self.assertFalse(s.signals([bar]*5 + [down])['reversion'])
        self.assertTrue(s.signals([bar]*4 + [up, down._replace(c=8)])['reversion'])

    def test_no_gaps_or_split_leak(self):
        times = set(range(0, 20*s.BAR, s.BAR))
        self.assertEqual(s.opportunities(times, 0, 12*s.BAR), [6*s.BAR])
        for i in range(12):
            self.assertEqual(s.opportunities(times - {i*s.BAR}, 0, 12*s.BAR), [])
        self.assertEqual(s.opportunities(times, 7*s.BAR, 18*s.BAR), [])

    def test_fills_control_and_overlap(self):
        # Trigger on every bar on day one. Peers use the same clock the next day.
        data = {d+i*s.BAR: s.Candle(100+i, 100+i, 100+i, 100+i, i+1)
                for d in (0, s.DAY) for i in range(17)}
        for i in range(17):
            data[s.DAY+i*s.BAR] = s.Candle(100, 100, 100, 100, 1)
        times = s.opportunities(data, 0, s.DAY+17*s.BAR)
        sample = s.events(data, times)['momentum']
        self.assertEqual([e[0] for e in sample], [6*s.BAR, 10*s.BAR])
        self.assertAlmostEqual(sample[0][1], 40000/106)
        self.assertEqual(sample[0][2], 0)
        self.assertAlmostEqual(sample[0][3], 40000/107)
        self.assertFalse(s.events(data, [6*s.BAR])['momentum'])

    def test_paired_fills_and_delay(self):
        data = {d+i*s.BAR: s.Candle(100+i, 100+i, 100+i, 100+i, i+1)
                for d in (0, s.DAY) for i in range(40)}
        times = s.opportunities(data, 0, 2*s.DAY, hold=16)
        short, long = [s.events(data, times, hold=h, spacing=16)['momentum']
                       for h in (4, 16)]
        self.assertEqual([e[0] for e in short], [e[0] for e in long])
        self.assertEqual(len(long), 4)
        self.assertAlmostEqual(short[0][1], 40000/106)
        self.assertAlmostEqual(long[0][1], 160000/106)
        self.assertAlmostEqual(long[0][3], 160000/107)
        del data[23*s.BAR]
        self.assertNotIn(6*s.BAR, s.opportunities(data, 0, 2*s.DAY, hold=16))

    def test_bad_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/'bars.csv'
            row = '0,10,11,9,10,1\n'
            for bad in (row*2, '60,10,11,9,10,1', '0,10,9,9,10,1',
                        '0,10,11,9,10,nan', '0,10,11,9,10,0'):
                f.write_text(bad)
                with self.assertRaises(ValueError):
                    s.candles(f, 0, 900, 900)

    def test_costs_selection_and_gate(self):
        sample = [(i*s.DAY, 50, 20, 45) for i in range(30)]
        v = s.summary(sample)
        self.assertEqual([v[k] for k in ('net20','net40','net120','ex_best20','delayed20')],
                         [30, 10, -70, 30, 25])
        self.assertTrue(s.passes(v))
        for k in ('excess','net40','delayed20','ex_best20'):
            self.assertFalse(s.passes({**v, k:0}))
        self.assertFalse(s.passes(s.summary([])))
        self.assertEqual(s.select({'z':v, 'a':v, 'b':dict(v, n=29, excess=100)}), 'a')
        self.assertIsNone(s.select({'z':dict(v, days=9)}))

    @unittest.skipUnless(Path('data/build17/spreads.csv').exists(), 'private snapshot absent')
    def test_snapshot(self):
        report = s.run(Path('data/build17'), True)
        self.assertEqual(report, json.loads(Path('crypto_screen_results.json').read_text()))


if __name__ == '__main__':
    unittest.main()
