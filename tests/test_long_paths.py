"""Reading cached evidence must also work in a long Windows temporary folder."""
import tempfile
import unittest
from pathlib import Path

from helpers import SCRIPTS


class ReceiptIO(unittest.TestCase):
    def test_cached_failed_receipt_in_a_long_folder(self):
        from gpk import common
        self.assertTrue(SCRIPTS.is_dir())
        with tempfile.TemporaryDirectory() as parent:
            folder = Path(parent) / ("replay-" + "x" * 98) / ("reports-" + "y" * 72)
            target = folder / ("z" * 64 + ".20261227073839.1.json")
            self.assertGreater(len(str(target)), 260)
            try:
                self.assertEqual(common.write_json(target, {"attempt": 1}), target)
                self.assertEqual(common.read_json(target, optional=True), {"attempt": 1})
                common.write_json(target, {"attempt": 2})
                self.assertEqual(common.read_json(target)["attempt"], 2)
            finally:
                common.io_path(target).unlink(missing_ok=True)
                if common.io_path(folder).is_dir():
                    common.io_path(folder).rmdir()
