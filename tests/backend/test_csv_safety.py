"""Spreadsheet formula neutralisation shared by the analytics CSV exports."""

import importlib.util
import unittest

from backend import security
from backend.services import analytics


class CsvSafetyTests(unittest.TestCase):
    def test_formula_prefixes_are_neutralised(self):
        for prefix in ("=", "+", "-", "@", "\t", "\r"):
            with self.subTest(prefix=repr(prefix)):
                self.assertEqual(security.csv_safe(prefix + "SUM(A1)"), "'" + prefix + "SUM(A1)")

    def test_ordinary_values_are_unchanged(self):
        self.assertEqual(security.csv_safe("inverted index"), "inverted index")
        self.assertEqual(security.csv_safe(" =not-leading"), " =not-leading")
        self.assertEqual(security.csv_safe(None), "")
        self.assertEqual(security.csv_safe(42), "42")
        self.assertEqual(security.csv_safe(-1), "'-1")

    def test_exports_use_the_shared_rule(self):
        self.assertIs(analytics.csv_safe, security.csv_safe)
        if importlib.util.find_spec("pandas") is None:
            self.skipTest("pandas is not installed")
        from analysis import report
        self.assertIs(report.csv_safe, security.csv_safe)


if __name__ == "__main__":
    unittest.main()
