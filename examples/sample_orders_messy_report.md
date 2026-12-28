# Data Quality Report: `sample_orders_messy.csv`

Generated 2026-12-25 22:01 by data-quality-checker ([portfolio](https://thehosseinzarei.github.io/)).

## Quality score: 66.7 / 100 (Fair - needs attention)

| Metric | Value |
|---|---|
| Rows | 2,050 |
| Columns | 12 |
| Missing cells | 155 (0.63% of all cells) |
| Duplicate rows | 50 (2.44% of rows) |

## Scoring breakdown

Score starts at 100. Each check deducts `min(cap, affected share % x weight)` points (constant columns cost a flat amount each).

| Check | Count | Denominator | Affected share | Rule | Deduction |
|---|---:|---:|---:|---|---:|
| Missing values | 155 | 24,600 | 0.63% | min(20, share% x 5) | -3.15 |
| Duplicate rows | 50 | 2,050 | 2.44% | min(15, share% x 2) | -4.88 |
| Numeric outliers (IQR) | 35 | 6,085 | 0.58% | min(10, share% x 5) | -2.88 |
| Type inconsistencies | 40 | 6,125 | 0.65% | min(10, share% x 5) | -3.27 |
| Invalid dates | 35 | 2,050 | 1.71% | min(10, share% x 2.5) | -4.27 |
| Invalid emails | 45 | 1,990 | 2.26% | min(10, share% x 2.5) | -5.65 |
| Inconsistent categories | 80 | 6,120 | 1.31% | min(10, share% x 4) | -5.23 |
| Negative values | 15 | 6,085 | 0.25% | min(10, share% x 8) | -1.97 |
| Constant / near-constant columns | 1 | 12 | 8.33% | min(6, 2 per column) | -2.00 |

## Column profile

| Column | Type | Missing | Missing % | Unique | Cardinality % | Min | Median | Max | Outliers | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| order_id | text | 0 | 0.00% | 2,000 | 97.6% | - | - | - | 0 | - |
| customer_id | text | 0 | 0.00% | 493 | 24.0% | - | - | - | 0 | - |
| customer_name | text | 40 | 1.95% | 398 | 19.8% | - | - | - | 0 | - |
| email | email | 60 | 2.93% | 1,853 | 93.1% | - | - | - | 0 | 45 invalid emails |
| order_date | date | 0 | 0.00% | 368 | 18.0% | - | - | - | 0 | 35 invalid dates |
| product_category | categorical | 30 | 1.46% | 20 | 1.0% | - | - | - | 0 | 80 casing variants |
| quantity | numeric | 0 | 0.00% | 5 | 0.2% | 1.00 | 3.00 | 5.00 | 0 | - |
| unit_price | numeric | 0 | 0.00% | 1,762 | 86.0% | 60.00 | 119.91 | 180.00 | 0 | - |
| total_amount | numeric | 25 | 1.22% | 1,839 | 90.8% | -478.05 | 251.57 | 92,969.43 | 35 | 15 negatives; 40 non-numeric |
| status | categorical | 0 | 0.00% | 4 | 0.2% | - | - | - | 0 | - |
| currency | text | 0 | 0.00% | 1 | 0.0% | - | - | - | 0 | constant ('EUR') |
| country | categorical | 0 | 0.00% | 5 | 0.2% | - | - | - | 0 | - |

## Issues found

| Column | Issue | Count | Examples |
|---|---|---:|---|
| email | Invalid emails | 45 | `anna.example.com`, `anna@example`, `anna@@example.com`, `@example.com`, `anna example@test.com` |
| order_date | Invalid dates | 35 | `32/01/2025`, `2025-00-10`, `not-a-date`, `2025-02-30`, `2025-13-45` |
| product_category | Inconsistent category casing/whitespace | 80 | `CLOTHING`, `home`, `sports`, ` electronics `, `BOOKS` |
| total_amount | IQR outliers | 35 | `90,290.75`, `20,190.44`, `-478.05`, `-425.01`, `84,975.61` |
| total_amount | Type inconsistencies (non-numeric text) | 40 | `€1,589.85`, `€1,697.50`, `€1,307.25`, `€1,626.65`, `€1,023.70` |
| total_amount | Negative values | 15 | - |
| currency | Constant column (always 'EUR') | 1 | - |
