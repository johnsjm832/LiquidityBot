import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from audit import inspect_day


class DailyArchive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def sample(self, old=False, count=1440, change=None, member=None):
        day, start, step = (("2024-12-31", 1735603200000, 60000) if old else
                            ("2025-01-01", 1735689600000000, 60000000))
        path = self.root / f"BTCUSDT-1m-{day}.zip"
        rows = []
        for i in range(count):
            t = start + i * step
            price = 110 if i == 2 else 100
            rows.append([t, price, price+1, price-1, price, 1, t+step-1, 0, 0, 0, 0, 0])
        if change:
            change(rows)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(member or path.stem + ".csv",
                             "".join(",".join(map(str, row)) + "\n" for row in rows))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        Path(str(path) + ".CHECKSUM").write_text(f"{digest}  {path.name}\n")
        return path

    def test_milliseconds(self):
        self.assertEqual(inspect_day(self.sample(old=True))["bars"], 1440)

    def test_microseconds_and_gaps(self):
        self.assertEqual(inspect_day(self.sample())["within_day_fvg"],
                         {"bullish": 1, "bearish": 1})

    def test_tamper(self):
        path = self.sample()
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            inspect_day(path)

    def test_short_day(self):
        with self.assertRaisesRegex(ValueError, "1440"):
            inspect_day(self.sample(count=1439))

    def test_wrong_member(self):
        with self.assertRaisesRegex(ValueError, "layout"):
            inspect_day(self.sample(member="../x.csv"))

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "sequence"):
            inspect_day(self.sample(change=lambda rows: rows.insert(3, rows[2])))

    def test_missing_minute(self):
        with self.assertRaisesRegex(ValueError, "sequence"):
            inspect_day(self.sample(change=lambda rows: rows.pop(3)))

    def test_bad_fields(self):
        for column, value in [(0, 1735689600000), (6, 0), (1, 103), (2, "NaN"),
                              (3, 0), (4, "inf"), (5, -1)]:
            with self.subTest(column=column), self.assertRaises(ValueError):
                inspect_day(self.sample(change=lambda rows: rows[0].__setitem__(column, value)))
