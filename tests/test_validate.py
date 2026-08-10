"""
Unit tests for the QA/validation layer. Run with: pytest tests/ -v

These test the check functions in isolation against small hand-built
DataFrames, independent of the generated sample data, so they keep working
even if generate_sample_data.py's random output changes.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from validate import (
    check_business_rules,
    check_primary_key_uniqueness,
    check_referential_integrity,
    check_required_not_null,
    check_row_count_reconciliation,
    check_rejected_row_rate,
)


@pytest.fixture
def clean_fact():
    return pd.DataFrame(
        {
            "sale_id": [1, 2, 3],
            "date_id": [20250101, 20250102, 20250103],
            "product_id": [1, 2, 1],
            "customer_id": [10, None, 11],
            "store_id": [1, 1, 2],
            "quantity": [2, 1, 3],
            "unit_price": [10.0, 20.0, 5.0],
            "discount_pct": [0.1, 0.0, 0.2],
            "revenue": [18.0, 20.0, 12.0],
        }
    )


@pytest.fixture
def dims():
    return {
        "dim_product": pd.DataFrame({"product_id": [1, 2]}),
        "dim_store": pd.DataFrame({"store_id": [1, 2]}),
        "dim_date": pd.DataFrame({"date_id": [20250101, 20250102, 20250103]}),
        "dim_customer": pd.DataFrame({"customer_id": [10, 11]}),
    }


def test_referential_integrity_passes_when_all_fks_resolve(clean_fact, dims):
    results = check_referential_integrity(clean_fact, dims)
    assert all(r.passed for r in results)
    assert all(r.defect_count == 0 for r in results)


def test_referential_integrity_flags_orphan_product(clean_fact, dims):
    dims["dim_product"] = pd.DataFrame({"product_id": [1]})  # product_id=2 no longer exists
    results = check_referential_integrity(clean_fact, dims)
    product_check = next(r for r in results if "product_id" in r.name)
    assert not product_check.passed
    assert product_check.defect_count == 1


def test_referential_integrity_allows_null_customer(clean_fact, dims):
    results = check_referential_integrity(clean_fact, dims)
    customer_check = next(r for r in results if "customer_id" in r.name)
    assert customer_check.passed  # row 2 has a null customer_id (walk-in) — not a defect


def test_primary_key_uniqueness_detects_duplicates():
    df = pd.DataFrame({"sale_id": [1, 1, 2]})
    result = check_primary_key_uniqueness(df, "sale_id", "fact_sales")
    assert not result.passed
    assert result.defect_count == 2  # both rows sharing the duplicate id are flagged


def test_primary_key_uniqueness_passes_when_unique():
    df = pd.DataFrame({"sale_id": [1, 2, 3]})
    result = check_primary_key_uniqueness(df, "sale_id", "fact_sales")
    assert result.passed


def test_required_not_null_flags_nulls():
    df = pd.DataFrame({"store_id": [1, None, 3]})
    results = check_required_not_null(df, ["store_id"], "fact_sales")
    assert not results[0].passed
    assert results[0].defect_count == 1


def test_business_rules_flag_bad_quantity_and_discount():
    df = pd.DataFrame(
        {
            "quantity": [1, -1, 0],
            "unit_price": [10.0, 10.0, 10.0],
            "discount_pct": [0.1, 1.5, 0.0],
            "revenue": [9.0, -15.0, 0.0],
        }
    )
    results = check_business_rules(df)
    qty_check = next(r for r in results if "quantity" in r.name)
    discount_check = next(r for r in results if "discount_pct" in r.name)
    revenue_check = next(r for r in results if "revenue" in r.name)

    assert qty_check.defect_count == 2       # rows with quantity -1 and 0
    assert discount_check.defect_count == 1  # row with discount 1.5
    assert revenue_check.defect_count == 1   # row with revenue -15.0


def test_row_count_reconciliation_passes_when_accounted_for():
    result = check_row_count_reconciliation(raw_count=100, clean_count=90, rejected_count=10)
    assert result.passed


def test_row_count_reconciliation_fails_when_rows_go_missing():
    result = check_row_count_reconciliation(raw_count=100, clean_count=90, rejected_count=5)
    assert not result.passed
    assert result.defect_count == 5


def test_rejected_row_rate_warns_above_threshold():
    result = check_rejected_row_rate(raw_count=100, rejected_count=10, threshold=0.05)
    assert not result.passed

    result_ok = check_rejected_row_rate(raw_count=100, rejected_count=2, threshold=0.05)
    assert result_ok.passed
