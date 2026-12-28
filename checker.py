#!/usr/bin/env python3
"""Profile a CSV/Excel dataset and score its data quality (0-100).

Checks performed
----------------
* shape (rows / columns) and per-column missing-value rate
* exact duplicate rows
* numeric outliers via the IQR (1.5 x interquartile range) rule
* type inconsistencies: non-numeric text (e.g. "€1,234.56") sitting in
  an otherwise numeric column
* invalid dates in date-like columns
* invalid email addresses (regex) in email-like columns
* inconsistent casing / whitespace in categorical columns
  ("Electronics" vs "electronics" vs " ELECTRONICS ")
* negative values in numeric columns
* constant and near-constant columns, plus per-column cardinality

The overall score starts at 100 and subtracts a transparent, capped
deduction per check (see ``SCORING`` below and the report's scoring
table, which shows the affected share, weight and cap for every check).

Usage:
    python checker.py data/sample_orders_messy.csv
    python checker.py orders.xlsx --output-dir reports
    python checker.py orders.csv --format html
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import warnings
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Scoring rubric: deduction = min(cap, affected_share_percent * weight),
# except constant/near-constant columns, which cost a flat amount each.
# "Affected share" is defined per check in profile_dataframe().
SCORING = {
    "Missing values": {"weight": 5.0, "cap": 20.0},
    "Duplicate rows": {"weight": 2.0, "cap": 15.0},
    "Numeric outliers (IQR)": {"weight": 5.0, "cap": 10.0},
    "Type inconsistencies": {"weight": 5.0, "cap": 10.0},
    "Invalid dates": {"weight": 2.5, "cap": 10.0},
    "Invalid emails": {"weight": 2.5, "cap": 10.0},
    "Inconsistent categories": {"weight": 4.0, "cap": 10.0},
    "Negative values": {"weight": 8.0, "cap": 10.0},
    "Constant / near-constant columns": {"per_column": 2.0, "cap": 6.0},
}

NEAR_CONSTANT_THRESHOLD = 0.95  # >=95% one value (but not 100%)
NUMERIC_LIKE_THRESHOLD = 0.50   # >=50% of values parse as numbers
DATE_LIKE_THRESHOLD = 0.50      # >=50% of values parse as dates
MAX_CATEGORY_CARDINALITY = 50   # above this a column is free text / IDs


# --------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------
@dataclass
class ColumnProfile:
    name: str
    inferred_type: str = "text"  # numeric | date | email | categorical | text
    missing: int = 0
    missing_pct: float = 0.0
    unique: int = 0
    cardinality_pct: float = 0.0
    constant: bool = False
    near_constant: bool = False
    top_value: str = ""
    top_value_pct: float = 0.0
    # numeric-only
    numeric_count: int = 0
    minimum: float | None = None
    median: float | None = None
    maximum: float | None = None
    outliers: int = 0
    negatives: int = 0
    type_inconsistencies: int = 0
    # date / email / category
    invalid_dates: int = 0
    invalid_emails: int = 0
    inconsistent_categories: int = 0
    examples: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Deduction:
    check: str
    count: int
    denominator: int
    share_pct: float
    rule: str
    points: float


@dataclass
class Report:
    source: str
    rows: int
    columns: int
    duplicate_rows: int
    duplicate_pct: float
    missing_cells: int
    missing_pct: float
    column_profiles: list[ColumnProfile]
    deductions: list[Deduction]
    score: float
    grade: str
    generated_at: str


# --------------------------------------------------------------------------
# Loading and small helpers
# --------------------------------------------------------------------------
def load_dataset(path: Path) -> pd.DataFrame:
    """Load a CSV/TSV/XLSX file keeping raw values (dtype=object).

    Keeping raw values matters: a column that is 98% numbers and 2%
    "€1,234.56" text must stay visible as a type inconsistency instead
    of being silently coerced.
    """
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path, dtype=object)
    if suffix in {".csv", ".tsv", ".txt"}:
        if suffix == ".tsv":
            return pd.read_csv(path, dtype=object, sep="\t")
        # Sniff the delimiter: European Excel exports use ";" (because ","
        # is the decimal separator there), and assuming "," would read the
        # whole file as one garbage column.
        return pd.read_csv(path, dtype=object, sep=None, engine="python")
    raise ValueError(f"Unsupported file type '{suffix}'. Use .csv, .tsv or .xlsx.")


def is_missing(value: object) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    if isinstance(value, float) and pd.isna(value):
        return True
    return isinstance(value, str) and value.strip() == ""


def missing_mask(series: pd.Series) -> pd.Series:
    return series.map(is_missing)


def examples(values: list[object], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for value in values:
        text = str(value)
        if text not in seen:
            seen.append(text)
        if len(seen) == limit:
            break
    return seen


def grade_for(score: float) -> str:
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 60:
        return "Fair - needs attention"
    if score >= 40:
        return "Poor"
    return "Critical"


# --------------------------------------------------------------------------
# Profiling
# --------------------------------------------------------------------------
def profile_column(name: str, series: pd.Series, rows: int) -> ColumnProfile:
    profile = ColumnProfile(name=name)
    missing = missing_mask(series)
    profile.missing = int(missing.sum())
    profile.missing_pct = 100 * profile.missing / rows if rows else 0.0
    present = series[~missing]

    profile.unique = int(present.nunique(dropna=True))
    profile.cardinality_pct = 100 * profile.unique / len(present) if len(present) else 0.0

    if len(present):
        top_value, top_count = Counter(present.astype(str)).most_common(1)[0]
        profile.top_value = top_value
        profile.top_value_pct = 100 * top_count / len(present)
        profile.constant = profile.unique == 1
        profile.near_constant = (
            not profile.constant
            and top_count / len(present) >= NEAR_CONSTANT_THRESHOLD
        )

    if not len(present):
        return profile

    # --- Numeric-like? ---------------------------------------------------
    numeric = pd.to_numeric(present, errors="coerce")
    numeric_share = numeric.notna().mean()
    name_lower = name.lower()
    email_like_name = "email" in name_lower or "mail" in name_lower
    date_like_name = "date" in name_lower or "time" in name_lower

    if numeric_share >= NUMERIC_LIKE_THRESHOLD and not email_like_name:
        profile.inferred_type = "numeric"
        values = numeric.dropna()
        profile.numeric_count = int(len(values))
        profile.type_inconsistencies = int(numeric.isna().sum())
        if profile.type_inconsistencies:
            profile.examples["type_inconsistencies"] = examples(
                present[numeric.isna()].tolist()
            )
        if len(values):
            profile.minimum = float(values.min())
            profile.median = float(values.median())
            profile.maximum = float(values.max())
            profile.negatives = int((values < 0).sum())
            q1, q3 = values.quantile(0.25), values.quantile(0.75)
            iqr = q3 - q1
            if iqr > 0:
                lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                outlier_values = values[(values < lower) | (values > upper)]
                profile.outliers = int(len(outlier_values))
                if profile.outliers:
                    profile.examples["outliers"] = examples(
                        [f"{v:,.2f}" for v in outlier_values.tolist()]
                    )
        return profile

    # --- Email-like? -------------------------------------------------------
    at_share = present.astype(str).str.contains("@", regex=False).mean()
    if email_like_name or at_share >= 0.30:
        profile.inferred_type = "email"
        invalid = present[~present.astype(str).str.strip().str.match(EMAIL_RE)]
        profile.invalid_emails = int(len(invalid))
        if profile.invalid_emails:
            profile.examples["invalid_emails"] = examples(invalid.tolist())
        return profile

    # --- Date-like? ---------------------------------------------------------
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed_dates = pd.to_datetime(present, errors="coerce", format="mixed")
    date_share = parsed_dates.notna().mean()
    if date_like_name or date_share >= DATE_LIKE_THRESHOLD:
        profile.inferred_type = "date"
        invalid = present[parsed_dates.isna()]
        profile.invalid_dates = int(len(invalid))
        if profile.invalid_dates:
            profile.examples["invalid_dates"] = examples(invalid.tolist())
        return profile

    # --- Categorical: inconsistent casing / whitespace ---------------------
    normalised = present.astype(str).str.strip().str.lower()
    if 2 <= normalised.nunique() <= MAX_CATEGORY_CARDINALITY:
        profile.inferred_type = "categorical"
        # Canonical form = most frequent raw spelling of each normalised value.
        canonical: dict[str, str] = {}
        for norm_value, group in present.groupby(normalised):
            canonical[norm_value] = Counter(group.astype(str)).most_common(1)[0][0]
        inconsistent = present[
            [str(v) != canonical[n] for v, n in zip(present, normalised)]
        ]
        profile.inconsistent_categories = int(len(inconsistent))
        if profile.inconsistent_categories:
            profile.examples["inconsistent_categories"] = examples(
                inconsistent.tolist()
            )
    return profile


def profile_dataframe(df: pd.DataFrame, source: str) -> Report:
    rows, columns = df.shape
    # Iterate by position, not by name: with duplicate column names
    # df[name] returns a DataFrame, which breaks per-column profiling.
    profiles = [
        profile_column(str(col), df.iloc[:, i], rows)
        for i, col in enumerate(df.columns)
    ]

    duplicate_rows = int(df.duplicated(keep="first").sum())
    missing_cells = sum(p.missing for p in profiles)
    total_cells = rows * columns

    numeric_values = sum(p.numeric_count for p in profiles)
    numeric_present = numeric_values + sum(p.type_inconsistencies for p in profiles)
    date_present = sum(
        rows - p.missing for p in profiles if p.inferred_type == "date"
    )
    email_present = sum(
        rows - p.missing for p in profiles if p.inferred_type == "email"
    )
    category_present = sum(
        rows - p.missing for p in profiles if p.inferred_type == "categorical"
    )
    constant_columns = sum(1 for p in profiles if p.constant or p.near_constant)

    # (check name, affected count, denominator for the affected share)
    checks: list[tuple[str, int, int]] = [
        ("Missing values", missing_cells, total_cells),
        ("Duplicate rows", duplicate_rows, rows),
        ("Numeric outliers (IQR)", sum(p.outliers for p in profiles), numeric_values),
        ("Type inconsistencies", sum(p.type_inconsistencies for p in profiles), numeric_present),
        ("Invalid dates", sum(p.invalid_dates for p in profiles), date_present),
        ("Invalid emails", sum(p.invalid_emails for p in profiles), email_present),
        ("Inconsistent categories", sum(p.inconsistent_categories for p in profiles), category_present),
        ("Negative values", sum(p.negatives for p in profiles), numeric_values),
    ]

    deductions: list[Deduction] = []
    for check, count, denominator in checks:
        share_pct = 100 * count / denominator if denominator else 0.0
        rule = SCORING[check]
        points = min(rule["cap"], share_pct * rule["weight"])
        deductions.append(
            Deduction(
                check=check,
                count=count,
                denominator=denominator,
                share_pct=share_pct,
                rule=f"min({rule['cap']:.0f}, share% x {rule['weight']:g})",
                points=round(points, 2),
            )
        )

    rule = SCORING["Constant / near-constant columns"]
    points = min(rule["cap"], constant_columns * rule["per_column"])
    deductions.append(
        Deduction(
            check="Constant / near-constant columns",
            count=constant_columns,
            denominator=columns,
            share_pct=100 * constant_columns / columns if columns else 0.0,
            rule=f"min({rule['cap']:.0f}, {rule['per_column']:.0f} per column)",
            points=round(points, 2),
        )
    )

    score = max(0.0, 100.0 - sum(d.points for d in deductions))
    return Report(
        source=source,
        rows=rows,
        columns=columns,
        duplicate_rows=duplicate_rows,
        duplicate_pct=100 * duplicate_rows / rows if rows else 0.0,
        missing_cells=missing_cells,
        missing_pct=100 * missing_cells / total_cells if total_cells else 0.0,
        column_profiles=profiles,
        deductions=deductions,
        score=round(score, 1),
        grade=grade_for(score),
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )


# --------------------------------------------------------------------------
# Rendering: console, Markdown, HTML
# --------------------------------------------------------------------------
def issue_lines(report: Report) -> list[tuple[str, str, int, list[str]]]:
    """(column, issue label, count, example values) for every issue found."""
    labels = {
        "outliers": "IQR outliers",
        "type_inconsistencies": "Type inconsistencies (non-numeric text)",
        "invalid_dates": "Invalid dates",
        "invalid_emails": "Invalid emails",
        "inconsistent_categories": "Inconsistent category casing/whitespace",
    }
    lines = []
    for p in report.column_profiles:
        for key, label in labels.items():
            count = getattr(p, key)
            if count:
                lines.append((p.name, label, count, p.examples.get(key, [])))
        if p.negatives:
            lines.append((p.name, "Negative values", p.negatives, []))
        if p.constant:
            lines.append((p.name, f"Constant column (always '{p.top_value}')", 1, []))
        elif p.near_constant:
            lines.append(
                (p.name, f"Near-constant ({p.top_value_pct:.1f}% '{p.top_value}')", 1, [])
            )
    return lines


def render_console(report: Report) -> str:
    lines = [
        f"Data quality report: {report.source}",
        f"  Rows: {report.rows:,}   Columns: {report.columns}",
        f"  Missing cells: {report.missing_cells:,} ({report.missing_pct:.2f}%)",
        f"  Duplicate rows: {report.duplicate_rows:,} ({report.duplicate_pct:.2f}%)",
        "",
        "  Issues by check (count / affected share / points deducted):",
    ]
    for d in report.deductions:
        lines.append(
            f"    {d.check:<38} {d.count:>6,}  {d.share_pct:>6.2f}%  -{d.points:.2f}"
        )
    lines += ["", f"  QUALITY SCORE: {report.score:.1f} / 100  ({report.grade})"]
    return "\n".join(lines)


def _md_cell(text: object) -> str:
    return str(text).replace("|", "\\|")


def render_markdown(report: Report) -> str:
    lines = [
        f"# Data Quality Report: `{report.source}`",
        "",
        f"Generated {report.generated_at} by data-quality-checker "
        "([portfolio](https://thehosseinzarei.github.io/)).",
        "",
        f"## Quality score: {report.score:.1f} / 100 ({report.grade})",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Rows | {report.rows:,} |",
        f"| Columns | {report.columns} |",
        f"| Missing cells | {report.missing_cells:,} ({report.missing_pct:.2f}% of all cells) |",
        f"| Duplicate rows | {report.duplicate_rows:,} ({report.duplicate_pct:.2f}% of rows) |",
        "",
        "## Scoring breakdown",
        "",
        "Score starts at 100. Each check deducts "
        "`min(cap, affected share % x weight)` points "
        "(constant columns cost a flat amount each).",
        "",
        "| Check | Count | Denominator | Affected share | Rule | Deduction |",
        "|---|---:|---:|---:|---|---:|",
    ]
    for d in report.deductions:
        lines.append(
            f"| {d.check} | {d.count:,} | {d.denominator:,} | "
            f"{d.share_pct:.2f}% | {d.rule} | -{d.points:.2f} |"
        )
    lines += [
        "",
        "## Column profile",
        "",
        "| Column | Type | Missing | Missing % | Unique | Cardinality % | "
        "Min | Median | Max | Outliers | Notes |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for p in report.column_profiles:
        def num(v: float | None) -> str:
            return f"{v:,.2f}" if v is not None else "-"

        notes = []
        if p.constant:
            notes.append(f"constant ('{p.top_value}')")
        elif p.near_constant:
            notes.append(f"near-constant ({p.top_value_pct:.1f}% '{p.top_value}')")
        if p.negatives:
            notes.append(f"{p.negatives} negatives")
        if p.type_inconsistencies:
            notes.append(f"{p.type_inconsistencies} non-numeric")
        if p.invalid_dates:
            notes.append(f"{p.invalid_dates} invalid dates")
        if p.invalid_emails:
            notes.append(f"{p.invalid_emails} invalid emails")
        if p.inconsistent_categories:
            notes.append(f"{p.inconsistent_categories} casing variants")
        lines.append(
            f"| {_md_cell(p.name)} | {p.inferred_type} | {p.missing:,} | "
            f"{p.missing_pct:.2f}% | {p.unique:,} | {p.cardinality_pct:.1f}% | "
            f"{num(p.minimum)} | {num(p.median)} | {num(p.maximum)} | "
            f"{p.outliers:,} | {_md_cell('; '.join(notes) or '-')} |"
        )

    issues = issue_lines(report)
    lines += ["", "## Issues found", ""]
    if not issues:
        lines.append("No issues found. This dataset looks clean.")
    else:
        lines += ["| Column | Issue | Count | Examples |", "|---|---|---:|---|"]
        for column, label, count, ex in issues:
            example_text = ", ".join(f"`{_md_cell(e)}`" for e in ex) or "-"
            lines.append(
                f"| {_md_cell(column)} | {_md_cell(label)} | {count:,} | {example_text} |"
            )
    lines.append("")
    return "\n".join(lines)


def render_html(report: Report) -> str:
    esc = html.escape
    colour = (
        "#1a7f37" if report.score >= 90
        else "#4c9a2a" if report.score >= 75
        else "#d97706" if report.score >= 60
        else "#dc2626"
    )

    deduction_rows = "".join(
        f"<tr><td>{esc(d.check)}</td><td class='n'>{d.count:,}</td>"
        f"<td class='n'>{d.denominator:,}</td><td class='n'>{d.share_pct:.2f}%</td>"
        f"<td>{esc(d.rule)}</td><td class='n'>-{d.points:.2f}</td></tr>"
        for d in report.deductions
    )

    def num(v: float | None) -> str:
        return f"{v:,.2f}" if v is not None else "-"

    column_rows = ""
    for p in report.column_profiles:
        notes = []
        if p.constant:
            notes.append(f"constant ('{p.top_value}')")
        elif p.near_constant:
            notes.append(f"near-constant ({p.top_value_pct:.1f}% '{p.top_value}')")
        if p.negatives:
            notes.append(f"{p.negatives} negatives")
        if p.type_inconsistencies:
            notes.append(f"{p.type_inconsistencies} non-numeric")
        if p.invalid_dates:
            notes.append(f"{p.invalid_dates} invalid dates")
        if p.invalid_emails:
            notes.append(f"{p.invalid_emails} invalid emails")
        if p.inconsistent_categories:
            notes.append(f"{p.inconsistent_categories} casing variants")
        column_rows += (
            f"<tr><td><code>{esc(p.name)}</code></td><td>{p.inferred_type}</td>"
            f"<td class='n'>{p.missing:,}</td><td class='n'>{p.missing_pct:.2f}%</td>"
            f"<td class='n'>{p.unique:,}</td><td class='n'>{p.cardinality_pct:.1f}%</td>"
            f"<td class='n'>{num(p.minimum)}</td><td class='n'>{num(p.median)}</td>"
            f"<td class='n'>{num(p.maximum)}</td><td class='n'>{p.outliers:,}</td>"
            f"<td>{esc('; '.join(notes) or '-')}</td></tr>"
        )

    issues = issue_lines(report)
    if issues:
        issue_rows = "".join(
            f"<tr><td><code>{esc(col)}</code></td><td>{esc(label)}</td>"
            f"<td class='n'>{count:,}</td>"
            f"<td>{esc(', '.join(ex) or '-')}</td></tr>"
            for col, label, count, ex in issues
        )
        issues_html = (
            "<table><tr><th>Column</th><th>Issue</th><th>Count</th>"
            f"<th>Examples</th></tr>{issue_rows}</table>"
        )
    else:
        issues_html = "<p>No issues found. This dataset looks clean.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Data Quality Report - {esc(report.source)}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         margin: 0; padding: 2rem 1rem; background: #f6f7f9; color: #1f2430; }}
  main {{ max-width: 960px; margin: 0 auto; background: #fff; border-radius: 12px;
          padding: 2rem; box-shadow: 0 2px 12px rgba(0,0,0,.08); }}
  h1 {{ font-size: 1.4rem; margin: 0 0 .25rem; }}
  h2 {{ font-size: 1.1rem; margin: 2rem 0 .75rem; }}
  .meta {{ color: #667085; font-size: .9rem; }}
  .score {{ display: flex; align-items: center; gap: 1.25rem; margin: 1.5rem 0; }}
  .badge {{ width: 110px; height: 110px; border-radius: 50%; flex: none;
            border: 8px solid {colour}; display: flex; flex-direction: column;
            align-items: center; justify-content: center; }}
  .badge b {{ font-size: 1.9rem; color: {colour}; line-height: 1; }}
  .badge span {{ font-size: .75rem; color: #667085; }}
  .grade {{ font-size: 1.2rem; font-weight: 600; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .88rem;
           display: block; overflow-x: auto; }}
  th, td {{ border-bottom: 1px solid #e5e7eb; padding: .45rem .6rem;
            text-align: left; white-space: nowrap; }}
  th {{ background: #f0f2f5; }}
  td.n, th.n {{ text-align: right; }}
  code {{ background: #f0f2f5; padding: .1rem .3rem; border-radius: 4px; }}
  footer {{ color: #667085; font-size: .85rem; margin-top: 2rem; }}
  a {{ color: #2563eb; }}
</style>
</head>
<body>
<main>
  <h1>Data Quality Report</h1>
  <p class="meta"><code>{esc(report.source)}</code> &middot; generated {report.generated_at}</p>

  <div class="score">
    <div class="badge"><b>{report.score:.1f}</b><span>/ 100</span></div>
    <div>
      <div class="grade">{esc(report.grade)}</div>
      <p class="meta">{report.rows:,} rows &times; {report.columns} columns &middot;
      {report.missing_cells:,} missing cells ({report.missing_pct:.2f}%) &middot;
      {report.duplicate_rows:,} duplicate rows ({report.duplicate_pct:.2f}%)</p>
    </div>
  </div>

  <h2>Scoring breakdown</h2>
  <p class="meta">Score starts at 100. Each check deducts
  <code>min(cap, affected share % &times; weight)</code> points
  (constant columns cost a flat amount each).</p>
  <table>
    <tr><th>Check</th><th class="n">Count</th><th class="n">Denominator</th>
    <th class="n">Affected share</th><th>Rule</th><th class="n">Deduction</th></tr>
    {deduction_rows}
  </table>

  <h2>Column profile</h2>
  <table>
    <tr><th>Column</th><th>Type</th><th class="n">Missing</th><th class="n">Missing %</th>
    <th class="n">Unique</th><th class="n">Cardinality %</th><th class="n">Min</th>
    <th class="n">Median</th><th class="n">Max</th><th class="n">Outliers</th><th>Notes</th></tr>
    {column_rows}
  </table>

  <h2>Issues found</h2>
  {issues_html}

  <footer>Generated by data-quality-checker &middot;
  <a href="https://thehosseinzarei.github.io/">Hossein - portfolio</a></footer>
</main>
</body>
</html>
"""


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Profile a CSV/Excel dataset and score its data quality."
    )
    parser.add_argument("input", type=Path, help="CSV, TSV or XLSX file to profile")
    parser.add_argument(
        "-o", "--output-dir", type=Path, default=Path("reports"),
        help="directory for report files (default: reports/)",
    )
    parser.add_argument(
        "--format", choices=["both", "md", "html"], default="both",
        help="report format to write (default: both)",
    )
    args = parser.parse_args(argv)

    if not args.input.exists():
        print(f"Error: file not found: {args.input}", file=sys.stderr)
        return 1
    try:
        df = load_dataset(args.input)
    except Exception as exc:  # unreadable / unsupported input
        print(f"Error: could not read {args.input}: {exc}", file=sys.stderr)
        return 1
    if df.empty or len(df.columns) == 0:
        print(f"Error: {args.input} contains no data.", file=sys.stderr)
        return 1

    report = profile_dataframe(df, source=args.input.name)
    print(render_console(report))

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stem = args.input.stem
    written = []
    if args.format in {"both", "md"}:
        md_path = args.output_dir / f"{stem}_report.md"
        md_path.write_text(render_markdown(report), encoding="utf-8")
        written.append(md_path)
    if args.format in {"both", "html"}:
        html_path = args.output_dir / f"{stem}_report.html"
        html_path.write_text(render_html(report), encoding="utf-8")
        written.append(html_path)
    for path in written:
        print(f"  Report written: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
