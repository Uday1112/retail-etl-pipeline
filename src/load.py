"""
Load layer: writes the conformed star schema into the SQLite warehouse.

The warehouse is rebuilt from scratch on each run (DROP + CREATE + bulk
INSERT) rather than upserted incrementally — appropriate for a nightly/batch
job over a full daily extract. An incremental/merge strategy would replace
this if source volume made full reloads too slow.
"""

import sqlite3
from pathlib import Path

import pandas as pd

from db_schema import create_schema
from logger import get_logger

log = get_logger("load")

BASE_DIR = Path(__file__).resolve().parent.parent
WAREHOUSE_PATH = BASE_DIR / "warehouse" / "warehouse.db"


def load_warehouse(transformed: dict, warehouse_path: Path = WAREHOUSE_PATH) -> None:
    warehouse_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(warehouse_path)
    try:
        create_schema(conn)

        transformed["dim_date"].to_sql("dim_date", conn, if_exists="append", index=False)
        transformed["dim_product"].to_sql("dim_product", conn, if_exists="append", index=False)
        transformed["dim_customer"].to_sql("dim_customer", conn, if_exists="append", index=False)
        transformed["dim_store"].to_sql("dim_store", conn, if_exists="append", index=False)
        transformed["fact_sales"].to_sql("fact_sales", conn, if_exists="append", index=False)

        conn.commit()

        counts = {}
        for table in ["dim_date", "dim_product", "dim_customer", "dim_store", "fact_sales"]:
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

        log.info(f"loaded warehouse at {warehouse_path}: {counts}")
    finally:
        conn.close()
