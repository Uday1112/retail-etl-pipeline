"""
Generates realistic, deliberately messy sample data across 3 disparate source
systems, mimicking the multi-source consolidation problem described in the
pipeline: a POS export (CSV/"Excel"), a cloud CRM (JSON/API-style), and an
ERP relational source (SQL tables, here backed by SQLite as a stand-in for
SQL Server).

Data quality issues are injected on purpose (dupes, orphan foreign keys,
bad types, inconsistent date formats, out-of-range values) so the QA /
validation layer in validate.py has real defects to catch.
"""

import json
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
random.seed(SEED)
np.random.seed(SEED)

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

N_CUSTOMERS = 800
N_PRODUCTS = 150
N_STORES = 20
N_SALES = 6000
START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 12, 31)

CATEGORIES = {
    "Electronics": ["Headphones", "Chargers", "Smart Home", "Cables"],
    "Home & Kitchen": ["Cookware", "Storage", "Small Appliances"],
    "Apparel": ["Men's Wear", "Women's Wear", "Footwear"],
    "Office": ["Stationery", "Furniture", "Printers"],
    "Grocery": ["Snacks", "Beverages", "Pantry"],
}
REGIONS = ["Ontario", "Quebec", "British Columbia", "Alberta", "Atlantic"]
SEGMENTS = ["Consumer", "Corporate", "Home Office"]
SEGMENT_CASING_NOISE = ["Consumer", "consumer", "CONSUMER", "Corporate", "corporate", "Home Office", "home office"]
CHANNELS = ["Retail", "Online"]


def _random_date(start: date, end: date) -> date:
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, delta))


def build_products() -> pd.DataFrame:
    rows = []
    for pid in range(1, N_PRODUCTS + 1):
        category = random.choice(list(CATEGORIES.keys()))
        subcategory = random.choice(CATEGORIES[category])
        rows.append(
            {
                "product_id": pid,
                "product_name": f"{subcategory} Item {pid}",
                "category": category,
                "subcategory": subcategory,
                "unit_cost": round(random.uniform(3, 250), 2),
                "is_active": 1 if random.random() > 0.05 else 0,
            }
        )
    df = pd.DataFrame(rows)

    # Inject defect: duplicate product_id rows with slightly conflicting data
    # (mimics a source system where the same SKU got entered twice)
    dupe_ids = random.sample(range(1, N_PRODUCTS + 1), 5)
    for pid in dupe_ids:
        orig = df[df.product_id == pid].iloc[0].copy()
        orig["unit_cost"] = round(orig["unit_cost"] * 1.1, 2)  # slightly different price entry
        df = pd.concat([df, pd.DataFrame([orig])], ignore_index=True)

    return df


def build_stores() -> pd.DataFrame:
    rows = []
    for sid in range(1, N_STORES + 1):
        rows.append(
            {
                "store_id": sid,
                "store_name": f"Store {sid:03d}",
                "region": random.choice(REGIONS),
                "channel": random.choice(CHANNELS),
            }
        )
    return pd.DataFrame(rows)


def build_customers() -> list[dict]:
    records = []
    for cid in range(1, N_CUSTOMERS + 1):
        has_email = random.random() > 0.06  # 6% missing emails, realistic CRM messiness
        records.append(
            {
                "customer_id": cid,
                "full_name": f"Customer {cid}",
                "email": f"customer{cid}@example.com" if has_email else None,
                "segment": random.choice(SEGMENT_CASING_NOISE),
                "region": random.choice(REGIONS),
                "signup_date": _random_date(date(2020, 1, 1), END_DATE).isoformat(),
            }
        )
    return records


def build_sales(products: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    valid_product_ids = products.product_id.unique().tolist()
    valid_store_ids = stores.store_id.unique().tolist()

    rows = []
    for sid in range(1, N_SALES + 1):
        d = _random_date(START_DATE, END_DATE)
        # ~15% of transactions have no loyalty-linked customer (walk-in)
        customer_id = random.randint(1, N_CUSTOMERS) if random.random() > 0.15 else None
        product_id = random.choice(valid_product_ids)
        store_id = random.choice(valid_store_ids)
        quantity = random.randint(1, 6)
        unit_price = round(random.uniform(5, 400), 2)
        discount_pct = round(random.choice([0, 0, 0, 0.05, 0.1, 0.15, 0.2]), 2)

        # Inconsistent date formatting across export batches
        date_str = d.isoformat() if random.random() > 0.3 else d.strftime("%m/%d/%Y")

        rows.append(
            {
                "sale_id": sid,
                "sale_date": date_str,
                "product_id": product_id,
                "store_id": store_id,
                "customer_id": customer_id,
                "quantity": quantity,
                "unit_price": unit_price,
                "discount_pct": discount_pct,
            }
        )

    df = pd.DataFrame(rows)

    # --- Inject defects for the QA layer to catch ---

    # 1. Duplicate sale_id rows (re-export overlap)
    dupes = df.sample(15, random_state=SEED).copy()
    df = pd.concat([df, dupes], ignore_index=True)

    # 2. Missing store_id
    missing_store_idx = df.sample(20, random_state=SEED + 1).index
    df.loc[missing_store_idx, "store_id"] = None

    # 3. Zero/negative quantity (data entry errors, not legitimate returns)
    bad_qty_idx = df.sample(10, random_state=SEED + 2).index
    df.loc[bad_qty_idx, "quantity"] = [0, -1, -2, 0, -1, 0, -3, 0, -1, 0]

    # 4. Missing unit_price
    missing_price_idx = df.sample(8, random_state=SEED + 3).index
    df.loc[missing_price_idx, "unit_price"] = None

    # 5. Orphan product_id (references a product that doesn't exist, e.g. delisted mid-export)
    orphan_product_idx = df.sample(12, random_state=SEED + 4).index
    df.loc[orphan_product_idx, "product_id"] = [9001 + i for i in range(12)]

    # 6. Orphan customer_id (references a customer never synced from CRM)
    orphan_cust_idx = df[df.customer_id.notna()].sample(10, random_state=SEED + 5).index
    df.loc[orphan_cust_idx, "customer_id"] = [8001 + i for i in range(10)]

    # 7. discount_pct entered as whole percent instead of fraction (50 instead of 0.5)
    bad_discount_idx = df.sample(10, random_state=SEED + 6).index
    df.loc[bad_discount_idx, "discount_pct"] = [random.choice([25, 50, 75]) for _ in range(10)]

    return df.reset_index(drop=True)


def main():
    print("Generating source data...")

    products = build_products()
    stores = build_stores()
    customers = build_customers()
    sales = build_sales(products, stores)

    # --- Source 1: POS export -> CSV ("Excel files" source system) ---
    sales_path = RAW_DIR / "pos_sales.csv"
    sales.to_csv(sales_path, index=False)
    print(f"  wrote {sales_path}  ({len(sales)} rows)")

    # --- Source 2: Cloud CRM -> JSON ---
    crm_path = RAW_DIR / "crm_customers.json"
    with open(crm_path, "w") as f:
        json.dump(customers, f, indent=2)
    print(f"  wrote {crm_path}  ({len(customers)} rows)")

    # --- Source 3: ERP relational source -> SQLite ("SQL Server tables" stand-in) ---
    erp_path = RAW_DIR / "erp_source.db"
    if erp_path.exists():
        erp_path.unlink()
    conn = sqlite3.connect(erp_path)
    products.to_sql("products", conn, index=False)
    stores.to_sql("stores", conn, index=False)
    conn.close()
    print(f"  wrote {erp_path}  (products={len(products)}, stores={len(stores)})")

    print("Done. Raw data staged in data/raw/")


if __name__ == "__main__":
    main()
