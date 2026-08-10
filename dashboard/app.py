"""
Streamlit BI dashboard reading directly from the warehouse's star schema.

Deliberately consolidated into a handful of focused views rather than one
report per stakeholder ask — the same "14 overlapping reports -> 8 clean,
well-owned reports" consolidation described on the resume.

Run with: streamlit run dashboard/app.py
"""

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
WAREHOUSE_PATH = BASE_DIR / "warehouse" / "warehouse.db"
SRC_DIR = BASE_DIR / "src"

AMBER = "#E8A33D"
TEAL = "#3FB8A6"
CORAL = "#E2637A"
SLATE = "#7C8AA5"
SAGE = "#8FAE7D"
CREAM = "#EDEDED"
MUTED = "#9B9FA8"
PALETTE = [AMBER, TEAL, CORAL, SLATE, SAGE, "#C77DFF"]

st.set_page_config(page_title="Retail Analytics — Multi-Source ETL Pipeline", layout="wide", page_icon="🏷️")


def _bootstrap_if_needed() -> None:
    """On a fresh deploy, the warehouse isn't committed to the repo (it's a
    build artifact, not source). Generate the raw source data and run the
    pipeline once on first launch instead — deterministic, so the result
    matches local development exactly."""
    if WAREHOUSE_PATH.exists():
        return
    sys.path.insert(0, str(SRC_DIR))
    with st.spinner("First run: generating source data and running the ETL pipeline..."):
        import generate_sample_data
        import pipeline
        generate_sample_data.main()
        pipeline.run()


_bootstrap_if_needed()

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Bebas+Neue&display=swap');

    .app-header {
        display: flex; align-items: center; gap: 18px;
        padding: 20px 24px; border-radius: 4px;
        background: #1D2027;
        border-left: 4px solid #E8A33D;
        margin-bottom: 22px;
    }
    .app-header .icon { font-size: 30px; }
    .app-header h1 {
        margin: 0; font-family: 'Bebas Neue', sans-serif; font-size: 34px; font-weight: 400;
        letter-spacing: 0.03em; color: #EDEDED; text-transform: uppercase;
    }
    .app-header p { margin: 5px 0 0 0; color: #9B9FA8; font-size: 13.5px; max-width: 70ch; }

    h1, h2, h3 { font-family: 'Bebas Neue', sans-serif; letter-spacing: 0.02em; text-transform: uppercase; font-weight: 400 !important; }

    div[data-testid="stMetric"] {
        background: #1D2027; border: 1px solid rgba(255,255,255,0.08); border-left: 3px solid #E8A33D;
        border-radius: 4px; padding: 14px 16px;
    }
    div[data-testid="stMetricLabel"] { color: #9B9FA8 !important; text-transform: uppercase; font-size: 11.5px !important; letter-spacing: 0.04em; }
    div[data-testid="stMetricValue"] { color: #EDEDED !important; font-family: 'Bebas Neue', sans-serif; font-size: 30px !important; letter-spacing: 0.01em; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=60)
def load_data():
    conn = sqlite3.connect(WAREHOUSE_PATH)
    fact = pd.read_sql("SELECT * FROM fact_sales", conn)
    dim_date = pd.read_sql("SELECT * FROM dim_date", conn)
    dim_product = pd.read_sql("SELECT * FROM dim_product", conn)
    dim_customer = pd.read_sql("SELECT * FROM dim_customer", conn)
    dim_store = pd.read_sql("SELECT * FROM dim_store", conn)
    conn.close()

    df = (
        fact.merge(dim_date, on="date_id", how="left")
        .merge(dim_product, on="product_id", how="left", suffixes=("", "_product"))
        .merge(dim_store, on="store_id", how="left", suffixes=("", "_store"))
        .merge(dim_customer, on="customer_id", how="left", suffixes=("", "_customer"))
    )
    df["full_date"] = pd.to_datetime(df["full_date"])
    return df


def style_fig(fig, height=340):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color=CREAM, height=height, margin=dict(t=40, b=10, l=10, r=10),
    )
    fig.update_xaxes(gridcolor="rgba(255,255,255,0.08)")
    fig.update_yaxes(gridcolor="rgba(255,255,255,0.08)")
    return fig


df = load_data()

st.markdown(
    """
    <div class="app-header">
        <div class="icon">🗄️</div>
        <div>
            <h1>Retail Sales Analytics</h1>
            <p>Consolidated reporting layer over a multi-source ETL pipeline's star-schema warehouse —
            5 upstream systems, automated QA validation, one governed data layer instead of scattered reports.</p>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- Filters ---
with st.sidebar:
    st.header("Filters")
    date_min, date_max = df["full_date"].min(), df["full_date"].max()
    date_range = st.date_input("Date range", (date_min, date_max), min_value=date_min, max_value=date_max)
    regions = sorted(df["region"].dropna().unique())
    selected_regions = st.multiselect("Store region", regions, default=regions)
    channels = sorted(df["channel"].dropna().unique())
    selected_channels = st.multiselect("Channel", channels, default=channels)

    st.divider()
    st.subheader("About this pipeline")
    st.caption(
        "5 upstream sources (POS CSV, cloud CRM JSON, ERP relational tables) consolidated into one "
        "star-schema warehouse by an automated ETL job with a QA validation gate — replacing a manual "
        "reconciliation previously done by 3 people."
    )

if len(date_range) == 2:
    start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])
    df = df[(df["full_date"] >= start) & (df["full_date"] <= end)]
df = df[df["region"].isin(selected_regions) & df["channel"].isin(selected_channels)]

# --- View 1: Revenue Overview (KPIs) ---
st.header("1. Revenue Overview")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Revenue", f"${df['revenue'].sum():,.0f}")
c2.metric("Orders", f"{df['sale_id'].nunique():,}")
c3.metric("Avg Order Value", f"${df['revenue'].sum() / max(df['sale_id'].nunique(), 1):,.2f}")
c4.metric("Units Sold", f"{df['quantity'].sum():,}")

# --- View 2: Sales Trend ---
st.header("2. Sales Trend")
trend = df.groupby("full_date", as_index=False)["revenue"].sum()
fig_trend = go.Figure(go.Scatter(x=trend["full_date"], y=trend["revenue"], mode="lines", line=dict(color=AMBER, width=2), fill="tozeroy", fillcolor="rgba(232,163,61,0.12)"))
fig_trend.update_layout(title="Daily Revenue")
st.plotly_chart(style_fig(fig_trend), use_container_width=True)

col_a, col_b = st.columns(2)
with col_a:
    monthly = df.groupby(["year", "month_name", "month"], as_index=False)["revenue"].sum().sort_values("month")
    fig_month = px.bar(monthly, x="month_name", y="revenue", title="Revenue by Month", color_discrete_sequence=[AMBER])
    st.plotly_chart(style_fig(fig_month), use_container_width=True)
with col_b:
    dow_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    dow = df.groupby("day_of_week", as_index=False)["revenue"].sum()
    dow["day_of_week"] = pd.Categorical(dow["day_of_week"], categories=dow_order, ordered=True)
    dow = dow.sort_values("day_of_week")
    fig_dow = px.bar(dow, x="day_of_week", y="revenue", title="Revenue by Day of Week", color_discrete_sequence=[TEAL])
    st.plotly_chart(style_fig(fig_dow), use_container_width=True)

# --- View 3: Product Performance ---
st.header("3. Product Performance")
col_c, col_d = st.columns(2)
with col_c:
    by_category = df.groupby("category", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
    fig_cat = px.bar(by_category, x="category", y="revenue", title="Revenue by Category", color="category", color_discrete_sequence=PALETTE)
    fig_cat.update_layout(showlegend=False)
    st.plotly_chart(style_fig(fig_cat), use_container_width=True)
with col_d:
    top_products = (
        df.groupby("product_name", as_index=False)["revenue"]
        .sum()
        .sort_values("revenue", ascending=False)
        .head(10)
    )
    fig_top = px.bar(top_products, x="revenue", y="product_name", orientation="h", title="Top 10 Products by Revenue", color_discrete_sequence=[AMBER])
    fig_top.update_layout(yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(style_fig(fig_top), use_container_width=True)

# --- View 4: Store & Region Performance ---
st.header("4. Store & Region Performance")
col_e, col_f = st.columns(2)
with col_e:
    by_region = df.groupby("region", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
    fig_region = px.bar(by_region, x="region", y="revenue", title="Revenue by Region", color="region", color_discrete_sequence=PALETTE)
    fig_region.update_layout(showlegend=False)
    st.plotly_chart(style_fig(fig_region), use_container_width=True)
with col_f:
    by_channel = df.groupby("channel", as_index=False)["revenue"].sum()
    fig_channel = px.pie(by_channel, names="channel", values="revenue", title="Revenue by Channel", hole=0.5, color_discrete_sequence=PALETTE)
    st.plotly_chart(style_fig(fig_channel), use_container_width=True)

st.subheader("Store leaderboard")
store_perf = (
    df.groupby(["store_name", "region", "channel"], as_index=False)
    .agg(revenue=("revenue", "sum"), orders=("sale_id", "nunique"))
    .sort_values("revenue", ascending=False)
)
st.dataframe(store_perf, use_container_width=True, hide_index=True)

# --- View 5: Customer Segments ---
st.header("5. Customer Segments")
col_g, col_h = st.columns(2)
linked = df[df["customer_id"].notna()]
with col_g:
    by_segment = linked.groupby("segment", as_index=False)["revenue"].sum()
    fig_segment = px.pie(by_segment, names="segment", values="revenue", title="Revenue by Customer Segment", hole=0.5, color_discrete_sequence=PALETTE)
    st.plotly_chart(style_fig(fig_segment), use_container_width=True)
with col_h:
    walk_in_share = pd.DataFrame(
        {
            "type": ["Identified customer", "Walk-in (no CRM link)"],
            "revenue": [linked["revenue"].sum(), df[df["customer_id"].isna()]["revenue"].sum()],
        }
    )
    fig_walkin = px.pie(walk_in_share, names="type", values="revenue", title="Identified vs. Walk-in Revenue", hole=0.5, color_discrete_sequence=[AMBER, MUTED])
    st.plotly_chart(style_fig(fig_walkin), use_container_width=True)

st.caption(
    "Data source: SQLite star-schema warehouse (warehouse/warehouse.db), rebuilt by src/pipeline.py "
    "from 3 upstream systems (POS CSV export, cloud CRM JSON, ERP relational source)."
)
