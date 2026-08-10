"""
Extract layer: pulls raw data out of 3 heterogeneous source systems and
returns them as plain pandas DataFrames. No cleaning happens here — that's
transform.py's job. Keeping extraction "dumb" makes it easy to swap a source
(e.g. point crm at a live REST API instead of a JSON dump) without touching
downstream logic.
"""

import sqlite3
from pathlib import Path

import pandas as pd

from logger import get_logger

log = get_logger("extract")

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"


def extract_pos_sales() -> pd.DataFrame:
    path = RAW_DIR / "pos_sales.csv"
    df = pd.read_csv(path)
    log.info(f"extracted {len(df)} rows from POS export ({path.name})")
    return df


def extract_crm_customers() -> pd.DataFrame:
    path = RAW_DIR / "crm_customers.json"
    df = pd.read_json(path)
    log.info(f"extracted {len(df)} rows from CRM ({path.name})")
    return df


def extract_erp_products_stores() -> tuple[pd.DataFrame, pd.DataFrame]:
    path = RAW_DIR / "erp_source.db"
    conn = sqlite3.connect(path)
    products = pd.read_sql("SELECT * FROM products", conn)
    stores = pd.read_sql("SELECT * FROM stores", conn)
    conn.close()
    log.info(f"extracted {len(products)} products and {len(stores)} stores from ERP ({path.name})")
    return products, stores


def extract_all() -> dict:
    """Pulls all three sources and returns them keyed by name, plus the raw
    row counts, so the caller can reconcile counts through the pipeline."""
    sales = extract_pos_sales()
    customers = extract_crm_customers()
    products, stores = extract_erp_products_stores()

    return {
        "sales": sales,
        "customers": customers,
        "products": products,
        "stores": stores,
        "raw_counts": {
            "sales": len(sales),
            "customers": len(customers),
            "products": len(products),
            "stores": len(stores),
        },
    }
