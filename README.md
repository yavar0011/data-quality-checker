# Data Quality Checker

A Python command-line tool that profiles a CSV or Excel dataset, detects
the data-quality problems that silently break reports and pipelines, and
scores the dataset from 0 to 100 with a fully transparent rubric.

Point it at a file and you get a console summary plus two shareable
reports: a Markdown report (renders nicely on GitHub) and a
self-contained HTML report (inline CSS, no external assets — email it,
archive it, or open it offline).

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![pandas](https://img.shields.io/badge/pandas-2.x-150458)
![License](https://img.shields.io/badge/license-MIT-green)

## Why this exists

In financial and operational reporting, the expensive bugs are rarely in
the code — they are in the data: an amount stored as `€1,234.56` text
that a `SUM` silently skips, a duplicated export inflating totals, a
category split across `Electronics` / `electronics` / ` ELECTRONICS `,
an impossible date, a negative amount where none should exist. This
tool is a fast first pass over any dataset before it feeds a dashboard,
a model, or a month-end report: what is broken, where, how much of it,
and how bad is it overall?

## What it checks

| Check | How it works | Why it matters |
|---|---|---|
| Shape & missing values | Row/column counts; missing count and % per column and overall | Missing keys and amounts break joins and totals |
| Duplicate rows | Exact duplicate detection (extra copies beyond the first) | Duplicated exports double-count revenue and volume |
| Numeric outliers | IQR rule: values below Q1 − 1.5·IQR or above Q3 + 1.5·IQR, per numeric column | Catches decimal-point errors and implausible amounts |
| Type inconsistencies | Non-numeric text (e.g. `€1,234.56`, `1,234`) inside an otherwise numeric column (≥50% of values parse as numbers) | Text amounts are silently dropped by numeric aggregation |
| Invalid dates | Unparseable values in date-like columns (name hints or ≥50% parse as dates) | `2025-13-45` and `not-a-date` break time-series reporting |
| Invalid emails | Regex validation in email-like columns | Bad addresses mean failed customer communication |
| Inconsistent categories | Casing/whitespace variants grouped by normalised value; rows differing from the canonical spelling are counted | Split categories fragment every `GROUP BY` |
| Negative values | Negative numbers in numeric columns | Negative amounts/prices usually signal refunds, sign errors or bad feeds |
| Constant / near-constant columns | One unique value, or ≥95% a single value | Dead columns carry no information and often hide a broken feed |
| Cardinality | Unique count and % per column | Distinguishes IDs, categories and free text at a glance |

Every issue in the report comes with example offending values, so you
can see exactly what to fix upstream.

## Scoring, explained

The score starts at **100** and each check deducts points in proportion
to how much of the data it affects, with a cap so no single problem can
dominate:

```
deduction = min(cap, affected_share_% × weight)
```

| Check | Affected share denominator | Weight | Cap |
|---|---|---:|---:|
| Missing values | all cells | 5 | 20 |
| Duplicate rows | all rows | 2 | 15 |
| Numeric outliers (IQR) | numeric values | 5 | 10 |
| Type inconsistencies | values in numeric-like columns | 5 | 10 |
| Invalid dates | values in date-like columns | 2.5 | 10 |
| Invalid emails | values in email-like columns | 2.5 | 10 |
| Inconsistent categories | values in categorical columns | 4 | 10 |
| Negative values | numeric values | 8 | 10 |
| Constant / near-constant columns | flat 2 points per column | — | 6 |

Negative values carry the highest weight (a sign error in money data is
severe even when rare); duplicates a lower one (common and easy to
deduplicate). Grade bands: **90+ Excellent · 75+ Good · 60+ Fair ·
40+ Poor · below 40 Critical**. The report shows every count,
denominator, share and deduction, so the score is auditable rather than
a black box.

## Quick start

```bash
git clone https://github.com/thehosseinzarei/data-quality-checker.git
cd data-quality-checker
pip install -r requirements.txt

# Profile the included messy sample dataset
python checker.py data/sample_orders_messy.csv

# Profile your own file (CSV, TSV or XLSX), choose where reports go
python checker.py path/to/orders.xlsx --output-dir reports
python checker.py path/to/orders.csv --format html   # or md / both
```

Reports are written as `<filename>_report.md` and
`<filename>_report.html` in the output directory (default `reports/`).

### Regenerate the sample data

`make_sample_data.py` builds a customer-orders dataset with a **known**
number of injected problems (seeded RNG, so it is fully reproducible)
and prints the ground truth. That makes the checker's accuracy
verifiable instead of a matter of trust:

```bash
python make_sample_data.py                 # messy sample, 2,000 base rows
python make_sample_data.py --clean --rows 300 --seed 7
python make_sample_data.py --rows 5000 --seed 1 --output data/big.csv
```

## Verified results

Run on the included sample (`data/sample_orders_messy.csv`, 2,050 rows ×
12 columns — 2,000 generated orders plus 50 injected duplicates), the
checker found **exactly** what the generator injected:

| Problem | Injected | Detected |
|---|---:|---:|
| Missing cells (email 60, name 40, category 30, amount 25) | 155 | **155** |
| Exact duplicate rows | 50 | **50** |
| Implausibly large amounts (IQR outliers) | 20 | **20**¹ |
| Negative amounts | 15 | **15** |
| Amounts stored as currency text (`€1,589.85`) | 40 | **40** |
| Invalid dates (`2025-13-45`, `32/01/2025`, …) | 35 | **35** |
| Invalid emails (`anna@@example.com`, …) | 45 | **45** |
| Category casing/whitespace variants | 80 | **80** |
| Constant columns (`currency` always `EUR`) | 1 | **1** |

¹ The report shows 35 IQR outliers in `total_amount`: the 20 injected
huge amounts plus the 15 negative amounts, which also fall outside the
IQR fences. Both problems are additionally reported on their own lines.

**Messy sample score: 66.7 / 100 (Fair — needs attention).**
**Clean sample score: 100.0 / 100 (Excellent)** — the included
`data/sample_orders_clean.csv` (300 rows) has no missing values,
duplicates, outliers or format problems, and the checker confirms it.
The same messy data converted to `.xlsx` produces identical results.

Example generated reports are in [`examples/`](examples/):
[sample_orders_messy_report.md](examples/sample_orders_messy_report.md) ·
[sample_orders_messy_report.html](examples/sample_orders_messy_report.html) ·
[sample_orders_clean_report.md](examples/sample_orders_clean_report.md)

### Example report snippet

```markdown
## Quality score: 66.7 / 100 (Fair - needs attention)

| Check | Count | Denominator | Affected share | Rule | Deduction |
|---|---:|---:|---:|---|---:|
| Missing values | 155 | 24,600 | 0.63% | min(20, share% x 5) | -3.15 |
| Duplicate rows | 50 | 2,050 | 2.44% | min(15, share% x 2) | -4.88 |
| Invalid emails | 45 | 1,990 | 2.26% | min(10, share% x 2.5) | -5.65 |
| Inconsistent categories | 80 | 6,120 | 1.31% | min(10, share% x 4) | -5.23 |
| ... | | | | | |

## Issues found

| Column | Issue | Count | Examples |
|---|---|---:|---|
| email | Invalid emails | 45 | `anna.example.com`, `anna@@example.com` |
| total_amount | Type inconsistencies | 40 | `€1,589.85`, `€1,697.50` |
| product_category | Inconsistent casing | 80 | `CLOTHING`, ` electronics ` |
```

Console output for the same run:

```text
Data quality report: sample_orders_messy.csv
  Rows: 2,050   Columns: 12
  Missing cells: 155 (0.63%)
  Duplicate rows: 50 (2.44%)

  Issues by check (count / affected share / points deducted):
    Missing values                            155    0.63%  -3.15
    Duplicate rows                             50    2.44%  -4.88
    Numeric outliers (IQR)                     35    0.58%  -2.88
    Type inconsistencies                       40    0.65%  -3.27
    Invalid dates                              35    1.71%  -4.27
    Invalid emails                             45    2.26%  -5.65
    Inconsistent categories                    80    1.31%  -5.23
    Negative values                            15    0.25%  -1.97
    Constant / near-constant columns            1    8.33%  -2.00

  QUALITY SCORE: 66.7 / 100  (Fair - needs attention)
```

## Project structure

```
data-quality-checker/
├── checker.py                  # main CLI: profiling, scoring, MD/HTML reports
├── make_sample_data.py         # seeded messy/clean sample generator (ground truth)
├── data/
│   ├── sample_orders_messy.csv # 2,050 rows with known injected problems
│   └── sample_orders_clean.csv # 300 clean rows (scores 100)
├── examples/                   # generated reports for both samples
├── tests/
│   └── test_checker.py         # unit tests (python -m unittest discover -s tests)
├── requirements.txt
└── README.md
```

## Tech stack

- **Python 3.10+** — `argparse` CLI, dataclasses, type hints
- **pandas** — loading, profiling, IQR statistics, duplicate detection
- **openpyxl** — Excel (`.xlsx`) input support
- Standard library only for reporting: hand-rendered Markdown and
  self-contained HTML with inline CSS (no templating engine, no
  JavaScript, no external assets)

Design notes: files are loaded with `dtype=object` so raw values are
preserved — a column that is 98% numbers and 2% `€1,234.56` text stays
visible as a type inconsistency instead of being silently coerced to
`NaN`. Column types (numeric / date / email / categorical) are inferred
from content and name hints, so the tool works on datasets it has never
seen.

## Tests

```bash
python -m unittest discover -s tests -v
```

Seven tests cover: clean data scoring 100, detection of each injected
problem type, constant-column flagging, report rendering, semicolon-CSV
delimiter sniffing (European Excel exports), pandas missing-value
sentinels (`pd.NA` / `pd.NaT`), and duplicate column names.

## Possible extensions

- Configurable thresholds and scoring weights via a YAML/JSON config
- Row-level export of offending records for upstream fixing
- Cross-column rules (e.g. `total = quantity × unit_price`)
- JSON output for CI quality gates ("fail the build below score 90")

## Author

**Hossein Zarei Karyani** — MSc Computer Science student in Finland,
working with big data, Python automation and SQL reporting, with a
background in financial data.

Portfolio: [thehosseinzarei.github.io](https://thehosseinzarei.github.io/)

## License

MIT — see [LICENSE](LICENSE).
