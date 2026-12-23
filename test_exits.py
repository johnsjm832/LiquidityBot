import unittest
from test_engine import BARS,D
from exits import path


class Exits(unittest.TestCase):
    def test_next_bar_trail(self):
        t=dict(entry=D(100),stop=D(98),rate=D(0))
        bars=[BARS[0]._replace(high=D(103)),BARS[1]]
        self.assertEqual(path(t,bars,"trail")[0],0)
        self.assertEqual(path(t,bars,"one")[0],1)
        self.assertEqual(path(t,bars[:1],"trail")[0],0)

    def test_stop_priority(self):
        t=dict(entry=D(100),stop=D(98),rate=D(0))
        b=BARS[0]._replace(high=D(105),low=D(96))
        self.assertEqual(path(t,[b],"base"),(-1,0,1))
