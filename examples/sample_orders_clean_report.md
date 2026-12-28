# Data Quality Report: `sample_orders_clean.csv`

Generated 2026-12-25 22:01 by data-quality-checker ([portfolio](https://thehosseinzarei.github.io/)).

## Quality score: 100.0 / 100 (Excellent)

| Metric | Value |
|---|---|
| Rows | 300 |
| Columns | 12 |
| Missing cells | 0 (0.00% of all cells) |
| Duplicate rows | 0 (0.00% of rows) |

## Scoring breakdown

Score starts at 100. Each check deducts `min(cap, affected share % x weight)` points (constant columns cost a flat amount each).

| Check | Count | Denominator | Affected share | Rule | Deduction |
|---|---:|---:|---:|---|---:|
| Missing values | 0 | 3,600 | 0.00% | min(20, share% x 5) | -0.00 |
| Duplicate rows | 0 | 300 | 0.00% | min(15, share% x 2) | -0.00 |
| Numeric outliers (IQR) | 0 | 900 | 0.00% | min(10, share% x 5) | -0.00 |
| Type inconsistencies | 0 | 900 | 0.00% | min(10, share% x 5) | -0.00 |
| Invalid dates | 0 | 300 | 0.00% | min(10, share% x 2.5) | -0.00 |
| Invalid emails | 0 | 300 | 0.00% | min(10, share% x 2.5) | -0.00 |
| Inconsistent categories | 0 | 1,200 | 0.00% | min(10, share% x 4) | -0.00 |
| Negative values | 0 | 900 | 0.00% | min(10, share% x 8) | -0.00 |
| Constant / near-constant columns | 0 | 12 | 0.00% | min(6, 2 per column) | -0.00 |

## Column profile

| Column | Type | Missing | Missing % | Unique | Cardinality % | Min | Median | Max | Outliers | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| order_id | text | 0 | 0.00% | 300 | 100.0% | - | - | - | 0 | - |
| customer_id | text | 0 | 0.00% | 222 | 74.0% | - | - | - | 0 | - |
| customer_name | text | 0 | 0.00% | 218 | 72.7% | - | - | - | 0 | - |
| email | email | 0 | 0.00% | 300 | 100.0% | - | - | - | 0 | - |
| order_date | date | 0 | 0.00% | 201 | 67.0% | - | - | - | 0 | - |
| product_category | categorical | 0 | 0.00% | 5 | 1.7% | - | - | - | 0 | - |
| quantity | numeric | 0 | 0.00% | 5 | 1.7% | 1.00 | 3.00 | 5.00 | 0 | - |
| unit_price | numeric | 0 | 0.00% | 291 | 97.0% | 60.00 | 119.69 | 180.00 | 0 | - |
| total_amount | numeric | 0 | 0.00% | 292 | 97.3% | 156.67 | 250.75 | 360.00 | 0 | - |
| status | categorical | 0 | 0.00% | 4 | 1.3% | - | - | - | 0 | - |
| currency | categorical | 0 | 0.00% | 3 | 1.0% | - | - | - | 0 | - |
| country | categorical | 0 | 0.00% | 5 | 1.7% | - | - | - | 0 | - |

## Issues found

No issues found. This dataset looks clean.
