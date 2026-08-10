# Retail Multi-Source ETL & Analytics Pipeline

An end-to-end data engineering project: consolidate 3 disparate source
systems into a governed star-schema warehouse, enforce data quality with an
automated QA layer, and serve the result through a consolidated BI
dashboard — the same shape of work described in the "Data Analyst" role on
my resume (ETL pipeline consolidating 5 source systems, QA/validation
catching defects before they reach downstream reports, 14 reports
consolidated into 8 clean ones).

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        A[POS export<br/>CSV]
        B[Cloud CRM<br/>JSON]
        C[ERP tables<br/>SQLite / SQL-Server-style]
    end

    subgraph Pipeline [src/pipeline.py]
        E[extract.py]
        T[transform.py<br/>clean, dedupe, conform]
        V[validate.py<br/>QA gate]
        L[load.py]
    end

    W[(warehouse.db<br/>star schema)]
    D[Streamlit dashboard]
    R[[reports/validation_report_*.md]]

    A --> E
    B --> E
    C --> E
    E --> T --> V
    V -- pass --> L --> W --> D
    V --> R
    V -- critical fail --> X[Abort load<br/>exit code 1]
```

## Data model

Star schema, optimized for the reporting access pattern (aggregate revenue
by date / product / store / customer):

- `fact_sales` — one row per transaction: quantity, unit_price, discount_pct, revenue
- `dim_date`, `dim_product`, `dim_customer`, `dim_store`

`customer_id` on `fact_sales` is a **nullable** FK — walk-in sales with no
loyalty/CRM link are valid and intentionally not forced to join.

## Why the sources are messy on purpose

`src/generate_sample_data.py` generates ~6,000 transactions across 3 source
formats and deliberately injects realistic defects: duplicate transaction
IDs from re-exported batches, missing store/price fields, orphaned foreign
keys (a sale referencing a delisted product or an un-synced customer),
inconsistent date formats between batches, and a discount field entered as
a whole percent (`50`) instead of a fraction (`0.5`) in some rows. This
gives the QA layer real defects to catch instead of validating clean data
that proves nothing.

## The QA / validation layer (`src/validate.py`)

Two lines of defense, mirroring how the actual production QA process works:

1. **transform-time filtering** — every row that fails a blocking rule
   (invalid quantity, missing store, orphan product FK, etc.) is routed to
   a `rejected` bucket with a logged reason instead of silently dropped.
   Fixable issues (bad discount encoding, un-synced customer link) are
   auto-corrected and counted, not discarded.
2. **post-load validation gate** — 19 checks covering referential
   integrity, primary-key uniqueness, required-field nulls, business rules
   (`quantity > 0`, `0 <= discount_pct <= 1`, `revenue >= 0`), and
   row-count reconciliation (every raw row must land in exactly one of
   clean/rejected — proves nothing silently vanished).

Any `CRITICAL` failure aborts the load and exits non-zero, so a scheduler
treats it as a failed run instead of publishing bad data. Every run writes
a timestamped Markdown report to `reports/` with the full defect breakdown
— on the sample data: **65 of 6,015 rows rejected (1.1%)**, with a
reason-by-reason count (missing_store_id: 20, duplicate_sale_id: 15,
orphan_product_id: 12, invalid_quantity: 10, missing_unit_price: 8).

## Dashboard (`dashboard/app.py`)

Five consolidated views instead of one dashboard per stakeholder request:
Revenue Overview (KPIs), Sales Trend, Product Performance, Store & Region
Performance, Customer Segments. Filterable by date range, region, and
channel.

## Setup

```bash
pip install -r requirements.txt
```

## Run it

```bash
# 1. Generate the messy source data (POS CSV, CRM JSON, ERP SQLite)
python src/generate_sample_data.py

# 2. Run the pipeline: extract -> transform -> validate -> load
python src/pipeline.py

# 3. Explore the results
streamlit run dashboard/app.py
```

Each pipeline run writes a log to `logs/pipeline_<timestamp>.log` and a QA
report to `reports/validation_report_<timestamp>.md`.

## Tests

```bash
pytest tests/ -v
```

Unit tests exercise the validation check functions directly (referential
integrity, PK uniqueness, null checks, business rules, row-count
reconciliation) against hand-built fixtures, independent of the randomly
generated sample data.

## Project layout

```
src/
  generate_sample_data.py   sample data across 3 source formats
  extract.py                pulls raw data from CSV / JSON / SQLite sources
  transform.py               cleans, dedupes, conforms into star schema
  validate.py                QA gate: 19 checks + Markdown report
  load.py, db_schema.py      warehouse DDL + load
  pipeline.py                orchestrator (the "scheduled job")
  logger.py                  shared logging config
dashboard/app.py             Streamlit BI layer
tests/test_validate.py       pytest suite for the QA layer
data/raw/                    generated source files (gitignored)
warehouse/warehouse.db       SQLite star-schema warehouse (gitignored)
logs/, reports/              run logs and QA reports (gitignored)
```

## How this maps to interview talking points

- *"Designed and built an ETL pipeline consolidating multiple source
  systems into a single data layer"* → `extract.py` pulling from CSV, JSON,
  and a relational source; `transform.py` conforming them into one star
  schema.
- *"Built a QA and data-validation process catching defects before they
  reached downstream reports"* → `validate.py`'s 19-check gate + the
  reject-with-reason lineage in `transform.py`.
- *"Rebuilt manually run reports as automated jobs"* → `pipeline.py` as the
  single entry point a scheduler calls, with a pass/fail exit code.
- *"Consolidated overlapping reports into clean, well-owned ones"* →
  `dashboard/app.py`'s 5 focused views over the same warehouse instead of
  one-off exports per request.

## Natural extensions (if asked "how would you scale this")

- Swap SQLite for the real target (Azure SQL Database / SQL Server) —
  `load.py` and `db_schema.py` are the only files that would change.
- Swap the local CSV/JSON files for live sources (REST call for the CRM,
  a real Azure-hosted DB connection for ERP) — only `extract.py` changes.
- Incremental/merge loads instead of full rebuild, once source volume makes
  a full nightly reload too slow.
- Orchestrate with Airflow/ADF instead of a single script, once there are
  dependencies across multiple pipelines.
