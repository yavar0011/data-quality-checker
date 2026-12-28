"""Unit tests for checker.py (run: python -m unittest discover -s tests)."""

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
import checker  # noqa: E402


def clean_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "order_id": [f"ORD-{i:03d}" for i in range(20)],
            "email": [f"user{i}@example.com" for i in range(20)],
            "order_date": ["2025-01-15"] * 10 + ["2025-02-20"] * 10,
            "product_category": ["Books", "Sports"] * 10,
            "total_amount": [100.0 + i for i in range(20)],
            "currency": ["EUR", "USD"] * 10,
        }
    ).astype(object)


class TestChecker(unittest.TestCase):
    def test_clean_data_scores_100(self):
        report = checker.profile_dataframe(clean_frame(), "clean.csv")
        self.assertEqual(report.score, 100.0)
        self.assertEqual(report.duplicate_rows, 0)
        self.assertEqual(report.missing_cells, 0)

    def test_detects_injected_problems(self):
        df = clean_frame()
        df.loc[0, "email"] = "not-an-email"
        df.loc[1, "email"] = None
        df.loc[2, "order_date"] = "2025-13-45"
        df.loc[3, "product_category"] = "books"  # casing variant
        df.loc[4, "total_amount"] = "€1,234.56"  # number as text
        df.loc[5, "total_amount"] = -50.0        # negative (also an outlier)
        df.loc[6, "total_amount"] = 99_999.0     # outlier
        df = pd.concat([df, df.iloc[[7]]], ignore_index=True)  # duplicate

        report = checker.profile_dataframe(df, "messy.csv")
        by_check = {d.check: d.count for d in report.deductions}
        self.assertEqual(by_check["Missing values"], 1)
        self.assertEqual(by_check["Duplicate rows"], 1)
        self.assertEqual(by_check["Invalid emails"], 1)
        self.assertEqual(by_check["Invalid dates"], 1)
        self.assertEqual(by_check["Inconsistent categories"], 1)
        self.assertEqual(by_check["Type inconsistencies"], 1)
        self.assertEqual(by_check["Negative values"], 1)
        self.assertEqual(by_check["Numeric outliers (IQR)"], 2)
        self.assertLess(report.score, 100)
        self.assertGreater(report.score, 0)

    def test_constant_column_flagged(self):
        df = clean_frame()
        df["currency"] = "EUR"
        report = checker.profile_dataframe(df, "constant.csv")
        profile = {p.name: p for p in report.column_profiles}["currency"]
        self.assertTrue(profile.constant)
        self.assertLess(report.score, 100)

    def test_semicolon_csv_is_sniffed(self):
        # European Excel exports use ";" as the delimiter.
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "orders.csv"
            path.write_text("name;amount\nA;10\nB;20\n", encoding="utf-8")
            df = checker.load_dataset(path)
        self.assertEqual(list(df.columns), ["name", "amount"])
        self.assertEqual(len(df), 2)

    def test_pandas_missing_sentinels_count_as_missing(self):
        self.assertTrue(checker.is_missing(pd.NA))
        self.assertTrue(checker.is_missing(pd.NaT))
        df = clean_frame()
        df.loc[0, "email"] = pd.NA
        report = checker.profile_dataframe(df, "na.csv")
        self.assertEqual(report.missing_cells, 1)

    def test_duplicate_column_names_do_not_crash(self):
        df = pd.DataFrame(
            [[1, "a"], [2, "b"], [3, "a"]], columns=["x", "x"], dtype=object
        )
        report = checker.profile_dataframe(df, "dup.csv")
        self.assertEqual([p.name for p in report.column_profiles], ["x", "x"])
        self.assertEqual(report.columns, 2)

    def test_reports_render(self):
        report = checker.profile_dataframe(clean_frame(), "clean.csv")
        self.assertIn("100.0 / 100", checker.render_markdown(report))
        html = checker.render_html(report)
        self.assertIn("100.0", html)
        self.assertNotIn("<script", html)  # self-contained, no external assets
        self.assertNotIn("<link", html)


if __name__ == "__main__":
    unittest.main()
