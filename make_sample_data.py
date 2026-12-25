#!/usr/bin/env python3
"""Generate a deliberately messy customer-orders dataset for testing.

The messy dataset contains a known number of injected data-quality
problems (missing values, duplicates, outliers, currency-formatted
numbers stored as text, invalid dates, invalid emails, inconsistent
category casing and negative amounts).  The generator prints exactly
how many of each problem it injected, so the output of ``checker.py``
can be verified against ground truth.

Usage:
    python make_sample_data.py                  # messy sample (default)
    python make_sample_data.py --clean          # clean sample, no problems
    python make_sample_data.py --rows 500 --seed 7 --output data/x.csv
"""

from __future__ import annotations

import argparse
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

FIRST_NAMES = [
    "Aino", "Elias", "Sofia", "Onni", "Venla", "Leo", "Aada", "Niilo",
    "Ella", "Oliver", "Aisha", "Mateo", "Yuki", "Priya", "Lars", "Freya",
    "Hugo", "Mila", "Noah", "Ines",
]
LAST_NAMES = [
    "Korhonen", "Virtanen", "Makinen", "Nieminen", "Hamalainen", "Laine",
    "Jarvinen", "Lehtonen", "Saarinen", "Laitinen", "Andersson", "Larsen",
    "Dubois", "Garcia", "Tanaka", "Sharma", "Muller", "Rossi", "Novak",
    "Kowalski",
]
CATEGORIES = ["Electronics", "Clothing", "Home", "Books", "Sports"]
STATUSES = ["Completed", "Shipped", "Pending", "Cancelled"]
STATUS_WEIGHTS = [0.62, 0.20, 0.12, 0.06]
COUNTRIES = ["Finland", "Sweden", "Estonia", "Germany", "Norway"]
COUNTRY_WEIGHTS = [0.55, 0.16, 0.12, 0.10, 0.07]

# How many of each problem to inject into the messy dataset.
INJECTIONS = {
    "missing_email": 60,
    "missing_customer_name": 40,
    "missing_product_category": 30,
    "missing_total_amount": 25,
    "duplicate_rows": 50,
    "amount_outliers": 20,
    "negative_amounts": 15,
    "currency_text_amounts": 40,
    "invalid_dates": 35,
    "invalid_emails": 45,
    "inconsistent_category_casing": 80,
}

INVALID_DATES = ["2025-13-45", "not-a-date", "32/01/2025", "2025-02-30", "2025-00-10"]
INVALID_EMAILS = [
    "anna.example.com",        # missing @
    "anna@@example.com",       # double @
    "anna@example",            # no dot in domain
    "anna example@test.com",   # space in address
    "@example.com",            # missing local part
]


def build_clean_frame(rows: int, rng: random.Random) -> pd.DataFrame:
    """Build a clean customer-orders frame with well-behaved distributions.

    Amounts are drawn from clipped normal distributions so that a clean
    dataset produces (almost) no IQR outliers: any outlier the checker
    reports on the messy sample really was injected.
    """
    start = date(2025, 1, 1)
    records = []
    for i in range(rows):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        unit_price = min(180.0, max(60.0, rng.gauss(120, 25)))
        total_amount = min(360.0, max(140.0, rng.gauss(250, 45)))
        records.append(
            {
                "order_id": f"ORD-{i + 1:05d}",
                "customer_id": f"CUST-{rng.randint(1, 500):04d}",
                "customer_name": f"{first} {last}",
                "email": f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example.com",
                "order_date": (start + timedelta(days=rng.randint(0, 364))).isoformat(),
                "product_category": rng.choice(CATEGORIES),
                "quantity": rng.randint(1, 5),
                "unit_price": round(unit_price, 2),
                "total_amount": round(total_amount, 2),
                "status": rng.choices(STATUSES, weights=STATUS_WEIGHTS)[0],
                "currency": rng.choices(
                    ["EUR", "USD", "SEK"], weights=[0.8, 0.12, 0.08]
                )[0],
                "country": rng.choices(COUNTRIES, weights=COUNTRY_WEIGHTS)[0],
            }
        )
    return pd.DataFrame.from_records(records)


def inject_problems(df: pd.DataFrame, rng: random.Random) -> tuple[pd.DataFrame, Counter]:
    """Inject known data-quality problems and return (frame, counts).

    Row indices for the different problem types are drawn without
    replacement from a single shuffled pool, so the injected problems do
    not overlap and each count stays exactly verifiable.  Duplicate rows
    are exact copies of clean rows appended at the end.
    """
    counts: Counter = Counter()
    df = df.copy()
    # Object dtype so we can store blanks, text amounts and bad dates.
    df = df.astype(object)

    pool = list(range(len(df)))
    rng.shuffle(pool)
    cursor = 0

    def take(n: int) -> list[int]:
        nonlocal cursor
        idx = pool[cursor : cursor + n]
        cursor += n
        return idx

    # --- Missing values -------------------------------------------------
    for column, key in [
        ("email", "missing_email"),
        ("customer_name", "missing_customer_name"),
        ("product_category", "missing_product_category"),
        ("total_amount", "missing_total_amount"),
    ]:
        idx = take(INJECTIONS[key])
        df.loc[idx, column] = None
        counts[key] = len(idx)

    # --- Outliers: implausibly large order totals -----------------------
    idx = take(INJECTIONS["amount_outliers"])
    for i in idx:
        df.at[i, "total_amount"] = round(rng.uniform(5_000, 99_999), 2)
    counts["amount_outliers"] = len(idx)

    # --- Negative amounts ----------------------------------------------
    idx = take(INJECTIONS["negative_amounts"])
    for i in idx:
        df.at[i, "total_amount"] = round(-rng.uniform(10, 500), 2)
    counts["negative_amounts"] = len(idx)

    # --- Numbers stored as text, with currency symbol and commas -------
    idx = take(INJECTIONS["currency_text_amounts"])
    for i in idx:
        value = float(df.at[i, "total_amount"]) * 5
        df.at[i, "total_amount"] = f"€{value:,.2f}"
    counts["currency_text_amounts"] = len(idx)

    # --- Invalid dates ---------------------------------------------------
    idx = take(INJECTIONS["invalid_dates"])
    for n, i in enumerate(idx):
        df.at[i, "order_date"] = INVALID_DATES[n % len(INVALID_DATES)]
    counts["invalid_dates"] = len(idx)

    # --- Invalid emails --------------------------------------------------
    idx = take(INJECTIONS["invalid_emails"])
    for n, i in enumerate(idx):
        df.at[i, "email"] = INVALID_EMAILS[n % len(INVALID_EMAILS)]
    counts["invalid_emails"] = len(idx)

    # --- Inconsistent category casing / whitespace ----------------------
    idx = take(INJECTIONS["inconsistent_category_casing"])
    for n, i in enumerate(idx):
        value = str(df.at[i, "product_category"])
        variant = n % 3
        if variant == 0:
            df.at[i, "product_category"] = value.lower()
        elif variant == 1:
            df.at[i, "product_category"] = value.upper()
        else:
            df.at[i, "product_category"] = f" {value.lower()} "
    counts["inconsistent_category_casing"] = len(idx)

    # --- Constant column: every order suddenly in EUR -------------------
    df["currency"] = "EUR"
    counts["constant_columns"] = 1

    # --- Exact duplicate rows (copies of untouched clean rows) ----------
    untouched = pool[cursor:]
    dup_idx = untouched[: INJECTIONS["duplicate_rows"]]
    df = pd.concat([df, df.loc[dup_idx]], ignore_index=True)
    counts["duplicate_rows"] = len(dup_idx)

    return df, counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=2000, help="base rows (default 2000)")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed (default 42)")
    parser.add_argument("--clean", action="store_true", help="generate a clean dataset")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="output CSV path (default: data/sample_orders_messy.csv or _clean.csv)",
    )
    args = parser.parse_args()

    rng = random.Random(args.seed)
    df = build_clean_frame(args.rows, rng)

    if args.clean:
        counts: Counter = Counter()
        default_name = "sample_orders_clean.csv"
    else:
        df, counts = inject_problems(df, rng)
        default_name = "sample_orders_messy.csv"

    output = args.output or Path(__file__).parent / "data" / default_name
    output.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output, index=False)

    print(f"Wrote {len(df):,} rows x {len(df.columns)} columns to {output}")
    if counts:
        total_missing = sum(v for k, v in counts.items() if k.startswith("missing_"))
        print("\nInjected problems (ground truth for checker.py):")
        for key in INJECTIONS:
            print(f"  {key:<36} {counts[key]:>5}")
        print(f"  {'constant_columns (currency)':<36} {counts['constant_columns']:>5}")
        print(f"  {'TOTAL missing cells':<36} {total_missing:>5}")
    else:
        print("Clean dataset: no problems injected.")


if __name__ == "__main__":
    main()
