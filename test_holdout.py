import unittest
from holdout import screen


class Gate(unittest.TestCase):
    def test_threshold(self):
        base = dict(n=15, mean_r=1, net_r=15, without_best=10)
        s = dict.fromkeys(('base','double_cost','delayed','complete_only'), base)
        self.assertEqual(screen(s, dict(n=30,mean_r=0)), [])
        base.update(n=14, without_best=0)
        s['delayed'] = dict(net_r=0)
        self.assertEqual(screen(s, base), ['delayed','sample','best_trade','benchmark'])

    def test_empty(self):
        s = dict.fromkeys(('base','double_cost','delayed','complete_only'),
                          dict(n=0, net_r=0, without_best=None))
        self.assertIn('sample', screen(s, dict(n=0)))
