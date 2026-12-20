import tempfile
import unittest
from unittest.mock import patch

from prepare import Path, date, datetime, equity_bytes, hashlib, inventory, restore, start, timezone


class Preparation(unittest.TestCase):
    def test_scope(self):
        files = inventory()
        self.assertEqual(len(files),196)
        self.assertFalse(any("2026-06" in str(p) for p in files))

    def test_continuation(self):
        day = date(2026,3,10)
        t = datetime.fromtimestamp(start(day),timezone.utc)
        row = dict(t=t.isoformat(),o=1.00,h=1.2,l=1,c=1.1,v=4,vw=1.03)
        def request(args):
            if args.get("page_token") == "next":
                return dict(bars={"SPY":[row]})
            return dict(bars={"QQQ":[row]}, next_page_token="next")
        raw = equity_bytes(day,request)
        self.assertEqual(raw.decode().splitlines()[0],f"SPY,{start(day)},1,1.2,1,1.1,4,1.03")
        with self.assertRaises(ValueError):
            equity_bytes(day,lambda args: dict(bars={"SPY":[row,row]}))
        with self.assertRaises(ValueError):
            equity_bytes(day,lambda args: dict(bars={},next_page_token="same"))

    def test_no_replacement(self):
        expected = hashlib.sha256(b"valid").hexdigest()
        with tempfile.TemporaryDirectory() as name, patch("prepare.panel",return_value=[]), \
                patch("prepare.inventory",return_value={Path("iex/input"):expected}):
            root = Path(name)
            with self.assertRaises(ValueError):
                restore(root)
            with self.assertRaises(ValueError):
                restore(root,lambda p:b"invalid")
            self.assertFalse((root/"iex/input").exists())
            self.assertEqual(restore(root,lambda p:b"valid")["restored"],1)
            self.assertEqual(restore(root)["restored"],0)
            (root/"iex/input").write_bytes(b"local changes")
            with self.assertRaises(ValueError):
                restore(root,lambda p:b"valid")
            self.assertEqual((root/"iex/input").read_bytes(),b"local changes")
