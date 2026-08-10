"""
Star-schema DDL for the analytics warehouse.

fact_sales sits at the center, referencing four conformed dimensions.
Chosen over a normalized OLTP-style model because it's optimized for the
BI/reporting access pattern (aggregate revenue by date/product/store/customer),
same rationale as the SQL Server star-schema work described on the resume.
"""

import sqlite3

DDL = """
DROP TABLE IF EXISTS fact_sales;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_store;

CREATE TABLE dim_date (
    date_id       INTEGER PRIMARY KEY,   -- YYYYMMDD
    full_date     TEXT NOT NULL,
    year          INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    TEXT NOT NULL,
    quarter       INTEGER NOT NULL,
    day_of_week   TEXT NOT NULL,
    is_weekend    INTEGER NOT NULL
);

CREATE TABLE dim_product (
    product_id    INTEGER PRIMARY KEY,
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    subcategory   TEXT NOT NULL,
    unit_cost     REAL NOT NULL,
    is_active     INTEGER NOT NULL
);

CREATE TABLE dim_customer (
    customer_id   INTEGER PRIMARY KEY,
    full_name     TEXT NOT NULL,
    email         TEXT,
    segment       TEXT NOT NULL,
    region        TEXT NOT NULL,
    signup_date   TEXT NOT NULL
);

CREATE TABLE dim_store (
    store_id      INTEGER PRIMARY KEY,
    store_name    TEXT NOT NULL,
    region        TEXT NOT NULL,
    channel       TEXT NOT NULL
);

CREATE TABLE fact_sales (
    sale_id       INTEGER PRIMARY KEY,
    date_id       INTEGER NOT NULL REFERENCES dim_date(date_id),
    product_id    INTEGER NOT NULL REFERENCES dim_product(product_id),
    customer_id   INTEGER REFERENCES dim_customer(customer_id),  -- nullable: walk-in sales
    store_id      INTEGER NOT NULL REFERENCES dim_store(store_id),
    quantity      INTEGER NOT NULL,
    unit_price    REAL NOT NULL,
    discount_pct  REAL NOT NULL,
    revenue       REAL NOT NULL
);

CREATE INDEX idx_fact_date ON fact_sales(date_id);
CREATE INDEX idx_fact_product ON fact_sales(product_id);
CREATE INDEX idx_fact_customer ON fact_sales(customer_id);
CREATE INDEX idx_fact_store ON fact_sales(store_id);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DDL)
    conn.commit()
