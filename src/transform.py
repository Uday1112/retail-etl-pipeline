"""
Transform layer: cleans and conforms the 3 raw sources into a star schema
(1 fact table + 4 dimensions) ready to load.

Design choices:
- Rows with a *blocking* defect (can't be safely modeled — e.g. no store,
  no price, references a product that doesn't exist) are routed to a
  `rejected` DataFrame instead of silently dropped, so validate.py can
  report exactly what was excluded and why.
- Rows with a *fixable* defect (a discount entered as "50" instead of
  "0.5", a customer_id that never synced from the CRM) are auto-corrected
  in place and counted, since dropping a whole sale over a soft data
  issue would distort revenue.
"""

from datetime import datetime

import numpy as np
import pandas as pd

from logger import get_logger

log = get_logger("transform")


def _parse_date(value: str):
    """Sources exported mixed date formats (ISO and MM/DD/YYYY). Try both."""
    for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(str(value), fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def clean_products(products_raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    before = len(products_raw)
    # Duplicate product_id entries (data-entry re-keying): keep the first,
    # since it reflects the original catalog entry.
    clean = products_raw.drop_duplicates(subset="product_id", keep="first").copy()
    n_dupes = before - len(clean)
    if n_dupes:
        log.warning(f"dim_product: dropped {n_dupes} duplicate product_id rows")
    clean["is_active"] = clean["is_active"].astype(int)
    return clean.reset_index(drop=True), n_dupes


def clean_stores(stores_raw: pd.DataFrame) -> pd.DataFrame:
    return stores_raw.copy()


def clean_customers(customers_raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    clean = customers_raw.drop_duplicates(subset="customer_id", keep="first").copy()
    # CRM export had inconsistent casing on segment ("consumer", "CONSUMER", ...)
    before_variants = clean["segment"].nunique()
    clean["segment"] = clean["segment"].str.strip().str.title()
    after_variants = clean["segment"].nunique()
    n_fixed = before_variants - after_variants
    if n_fixed:
        log.info(f"dim_customer: normalized segment casing ({before_variants} -> {after_variants} distinct values)")
    return clean.reset_index(drop=True), n_fixed


def clean_sales(
    sales_raw: pd.DataFrame,
    valid_product_ids: set,
    valid_customer_ids: set,
    valid_store_ids: set,
) -> dict:
    df = sales_raw.copy()
    df["reject_reasons"] = [[] for _ in range(len(df))]

    # 1. Parse dates (mixed formats)
    df["parsed_date"] = df["sale_date"].apply(_parse_date)
    for i in df.index[df["parsed_date"].isna()]:
        df.at[i, "reject_reasons"].append("invalid_date")

    # 2. Duplicate sale_id (re-exported rows) - keep first occurrence
    dup_mask = df.duplicated(subset="sale_id", keep="first")
    for i in df.index[dup_mask]:
        df.at[i, "reject_reasons"].append("duplicate_sale_id")

    # 3. Missing store_id
    for i in df.index[df["store_id"].isna()]:
        df.at[i, "reject_reasons"].append("missing_store_id")

    # 4. Invalid quantity (zero or negative — not a legitimate return record)
    for i in df.index[df["quantity"] <= 0]:
        df.at[i, "reject_reasons"].append("invalid_quantity")

    # 5. Missing unit_price
    for i in df.index[df["unit_price"].isna()]:
        df.at[i, "reject_reasons"].append("missing_unit_price")

    # 6. Orphan product_id (references a product not in the ERP catalog)
    for i in df.index[~df["product_id"].isin(valid_product_ids)]:
        df.at[i, "reject_reasons"].append("orphan_product_id")

    # --- Fixable (non-blocking) defects, corrected in place ---

    # 7. discount_pct entered as whole percent (25, 50, 75) instead of a fraction
    bad_discount_mask = df["discount_pct"] > 1
    n_discount_fixed = int(bad_discount_mask.sum())
    df.loc[bad_discount_mask, "discount_pct"] = df.loc[bad_discount_mask, "discount_pct"] / 100

    # 8. Orphan customer_id (never synced from CRM) -> treat as walk-in (null),
    # since the customer link is optional and dropping the whole sale would
    # be worse than losing the attribution.
    orphan_cust_mask = df["customer_id"].notna() & ~df["customer_id"].isin(valid_customer_ids)
    n_customer_fixed = int(orphan_cust_mask.sum())
    df.loc[orphan_cust_mask, "customer_id"] = np.nan

    has_reject = df["reject_reasons"].apply(len) > 0
    rejected = df[has_reject].copy()
    rejected["reject_reasons"] = rejected["reject_reasons"].apply(lambda r: ";".join(r))

    clean = df[~has_reject].copy()
    clean["sale_date"] = clean["parsed_date"]
    clean["date_id"] = clean["sale_date"].apply(lambda d: int(d.strftime("%Y%m%d")))
    clean["revenue"] = (clean["quantity"] * clean["unit_price"] * (1 - clean["discount_pct"])).round(2)
    clean["customer_id"] = clean["customer_id"].astype("Int64")  # nullable int
    clean["store_id"] = clean["store_id"].astype(int)
    clean["product_id"] = clean["product_id"].astype(int)

    fact_cols = [
        "sale_id", "date_id", "product_id", "customer_id", "store_id",
        "quantity", "unit_price", "discount_pct", "revenue",
    ]
    fact = clean[fact_cols].reset_index(drop=True)

    log.info(
        f"fact_sales: {len(sales_raw)} raw -> {len(fact)} clean, {len(rejected)} rejected "
        f"({n_discount_fixed} discount values corrected, {n_customer_fixed} orphan customer links nulled)"
    )

    return {
        "fact": fact,
        "rejected": rejected,
        "stats": {
            "raw_rows": len(sales_raw),
            "clean_rows": len(fact),
            "rejected_rows": len(rejected),
            "discount_pct_fixed": n_discount_fixed,
            "orphan_customer_fixed": n_customer_fixed,
        },
    }


def build_dim_date(fact: pd.DataFrame) -> pd.DataFrame:
    dates = sorted(set(pd.to_datetime(fact["date_id"], format="%Y%m%d")))
    rows = []
    for d in dates:
        rows.append(
            {
                "date_id": int(d.strftime("%Y%m%d")),
                "full_date": d.date().isoformat(),
                "year": d.year,
                "month": d.month,
                "month_name": d.strftime("%B"),
                "quarter": (d.month - 1) // 3 + 1,
                "day_of_week": d.strftime("%A"),
                "is_weekend": int(d.dayofweek >= 5),
            }
        )
    return pd.DataFrame(rows)


def run_transform(extracted: dict) -> dict:
    products, n_product_dupes = clean_products(extracted["products"])
    stores = clean_stores(extracted["stores"])
    customers, n_segment_fixed = clean_customers(extracted["customers"])

    sales_result = clean_sales(
        extracted["sales"],
        valid_product_ids=set(products["product_id"]),
        valid_customer_ids=set(customers["customer_id"]),
        valid_store_ids=set(stores["store_id"]),
    )
    dim_date = build_dim_date(sales_result["fact"])

    return {
        "dim_product": products,
        "dim_store": stores,
        "dim_customer": customers,
        "dim_date": dim_date,
        "fact_sales": sales_result["fact"],
        "rejected": sales_result["rejected"],
        "stats": {
            **sales_result["stats"],
            "product_duplicates_dropped": n_product_dupes,
            "customer_segment_values_normalized": n_segment_fixed,
        },
    }
