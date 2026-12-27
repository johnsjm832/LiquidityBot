"""Optional regression for the locally held, checksum-pinned archive."""
import json
from pathlib import Path
import unittest

from research_lab.compare import run


class History(unittest.TestCase):
    @unittest.skipUnless(Path('data/build17/TAO-USD.csv').exists(), 'private snapshot absent')
    def test_history(self):
        reference = json.loads(Path(__file__).with_name('results.json').read_text())
        # Keep the original experiment frozen. Only the first TAO period changed.
        reference['TAO-USD']['first'] = json.loads(
            Path(__file__).with_name('tao_decimal_first.json').read_text())
        self.assertEqual(run(Path('data/build17')), reference)
