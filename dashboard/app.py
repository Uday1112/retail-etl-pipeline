"""
Streamlit BI dashboard reading directly from the warehouse's star schema.

Deliberately consolidated into a handful of focused views rather than one
report per stakeholder ask — the same "14 overlapping reports -> 8 clean,
well-owned reports" consolidation described on the resume.

Run with: streamlit run dashboard/app.py
"""

import json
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
GEOJSON_PATH = BASE_DIR / "assets" / "canada_provinces.geojson"

# Our warehouse models "region" at a coarser grain than individual provinces
# (Atlantic Canada is one store region, not four) — this expands each region
# to every province it actually covers so the whole country gets shaded,
# rather than leaving Atlantic Canada blank on the map.
REGION_TO_PROVINCES = {
    "Ontario": ["Ontario"],
    "Quebec": ["Quebec"],
    "British Columbia": ["British Columbia"],
    "Alberta": ["Alberta"],
    "Atlantic": ["New Brunswick", "Nova Scotia", "Prince Edward Island", "Newfoundland and Labrador"],
}

BLUE = "#3B82F6"
GREEN = "#22C55E"
ORANGE = "#F5A623"
GRAY = "#9CA3AF"
DARK = "#14171F"
MUTED = "#6B7280"
PALETTE = [BLUE, GREEN, ORANGE, GRAY, "#8B5CF6", "#14B8A6"]

st.set_page_config(page_title="Retail Analytics — Multi-Source ETL Pipeline", layout="wide", page_icon="📊")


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
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] { font-family: 'Plus Jakarta Sans', sans-serif; }
    .stApp { background: #EEF3F8; font-family: 'Plus Jakarta Sans', sans-serif; }
    h1, h2, h3, h4, h5, h6 { font-family: 'Plus Jakarta Sans', sans-serif; }
    section[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid #E5EAF1; font-family: 'Plus Jakarta Sans', sans-serif; }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        background: #FFFFFF !important; border: none !important; border-radius: 20px !important;
        box-shadow: 0 4px 24px rgba(20,23,31,0.06); padding: 4px;
    }
    .card-title { font-size: 15px; font-weight: 700; color: #14171F; margin-bottom: 2px; }
    .card-sub { font-size: 12px; color: #9CA3AF; margin-bottom: 14px; }

    .top-header { display: flex; align-items: center; justify-content: space-between; padding: 6px 4px 22px 4px; flex-wrap: wrap; gap: 16px; }
    .top-header .brand { display: flex; align-items: center; gap: 12px; }
    .top-header .mark { width: 38px; height: 38px; border-radius: 11px; background: #14171F; color: #fff; display: flex; align-items: center; justify-content: center; font-size: 17px; }
    .top-header h1 { margin: 0; font-size: 26px; font-weight: 800; color: #14171F; }
    .stat-plain { display: flex; gap: 36px; flex-wrap: wrap; }
    .stat-item { display: flex; align-items: center; gap: 12px; }
    .stat-item .num { font-size: 28px; font-weight: 800; color: #14171F; letter-spacing: -0.01em; }
    .stat-item .lbl { font-size: 11.5px; color: #9CA3AF; line-height: 1.35; }

    /* Minimal, rounded sidebar controls (visual nod to the icon-rail reference,
       while keeping the real functional filters instead of decorative icons) */
    section[data-testid="stSidebar"] .stDateInput input,
    section[data-testid="stSidebar"] div[data-baseweb="select"] > div {
        border-radius: 12px !important; border-color: #E5EAF1 !important;
    }
    section[data-testid="stSidebar"] h2 { font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em; color: #9CA3AF; }
    span[data-baseweb="tag"] { border-radius: 8px !important; }

    .legend-row { display: flex; align-items: center; gap: 8px; margin: 9px 0; }
    .legend-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
    .legend-label { font-size: 11.5px; font-weight: 600; color: #6B7280; text-transform: uppercase; letter-spacing: 0.03em; white-space: nowrap; }
    .legend-leader { flex: 1; border-bottom: 1.5px dotted #D7DCE3; margin: 0 4px; height: 1px; min-width: 12px; }
    .legend-value { font-size: 12.5px; font-weight: 700; color: #14171F; white-space: nowrap; }

    span[data-baseweb="tag"] { background-color: #3B82F6 !important; }

    div[data-testid="stMetric"] { background: transparent; }
    div[data-testid="stMetricValue"] { font-size: 24px !important; font-weight: 800 !important; color: #14171F !important; }
    div[data-testid="stMetricLabel"] { color: #9CA3AF !important; font-size: 11.5px !important; text-transform: uppercase; letter-spacing: 0.03em; }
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


def style_fig(fig, height=300):
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=DARK, family="Plus Jakarta Sans, sans-serif"), height=height, margin=dict(t=10, b=10, l=10, r=10),
        showlegend=False,
    )
    fig.update_xaxes(gridcolor="rgba(20,23,31,0.05)")
    fig.update_yaxes(gridcolor="rgba(20,23,31,0.05)")
    return fig


def donut_with_center(labels, values, colors, center_value, center_label, height=210):
    fig = go.Figure(go.Pie(
        labels=labels, values=values, hole=0.72, marker=dict(colors=colors, line=dict(color="#fff", width=3)),
        textinfo="none", sort=False, direction="clockwise",
    ))
    fig.update_layout(
        showlegend=False, height=height, margin=dict(t=10, b=10, l=10, r=10),
        paper_bgcolor="rgba(0,0,0,0)",
        annotations=[
            dict(text=f"<b>{center_value}</b>", x=0.5, y=0.56, showarrow=False, font=dict(size=22, color=DARK, family="Plus Jakarta Sans, sans-serif")),
            dict(text=center_label, x=0.5, y=0.4, showarrow=False, font=dict(size=11, color=MUTED, family="Plus Jakarta Sans, sans-serif")),
        ],
    )
    return fig


@st.cache_data
def _load_geojson():
    return json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))


def render_canada_map(by_region: pd.DataFrame, height=270):
    geojson = _load_geojson()

    rows = []
    for _, r in by_region.iterrows():
        for province in REGION_TO_PROVINCES.get(r["region"], []):
            rows.append({"province": province, "revenue": r["revenue"], "region": r["region"]})
    province_df = pd.DataFrame(rows)

    fig = px.choropleth(
        province_df, geojson=geojson, locations="province", featureidkey="properties.name",
        color="revenue", color_continuous_scale=["#EAF1FE", BLUE], hover_name="province",
        hover_data={"province": False, "revenue": ":$,.0f"},
    )
    fig.update_geos(fitbounds="locations", visible=False, bgcolor="rgba(0,0,0,0)")
    fig.update_layout(
        height=height, margin=dict(t=0, b=0, l=0, r=0), paper_bgcolor="rgba(0,0,0,0)",
        coloraxis_showscale=False, font=dict(family="Plus Jakarta Sans, sans-serif"),
    )
    fig.update_traces(marker_line_color="#FFFFFF", marker_line_width=1.2)
    return fig


def render_legend(items):
    rows = "".join(
        f'<div class="legend-row"><span class="legend-dot" style="background:{color};"></span>'
        f'<span class="legend-label">{label}</span><span class="legend-leader"></span>'
        f'<span class="legend-value">{value}</span></div>'
        for label, color, value in items
    )
    st.markdown(rows, unsafe_allow_html=True)


df = load_data()

# --- Header ---
st.markdown(
    f"""
    <div class="top-header">
        <div class="brand">
            <div class="mark">🗄️</div>
            <h1>Retail Analytics</h1>
        </div>
        <div class="stat-plain">
            <div class="stat-item"><span class="num">${df['revenue'].sum()/1e6:.1f}M</span><span class="lbl">Total revenue<br>across all channels</span></div>
            <div class="stat-item"><span class="num">{df['sale_id'].nunique():,}</span><span class="lbl">Orders processed<br>and QA-validated</span></div>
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

# --- Row 1: Revenue by Region (donut) | Revenue by Channel (donut) ---
row1_a, row1_b = st.columns(2)

with row1_a:
    with st.container(border=True):
        st.markdown('<div class="card-title">Revenue by Region</div><div class="card-sub">Share of total revenue across store regions</div>', unsafe_allow_html=True)
        by_region = df.groupby("region", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
        colors = (PALETTE * 3)[: len(by_region)]
        d1, d2 = st.columns([1, 1])
        with d1:
            st.plotly_chart(
                donut_with_center(by_region["region"], by_region["revenue"], colors, f"${df['revenue'].sum()/1e6:.1f}M", "Total revenue"),
                use_container_width=True, config={"displayModeBar": False},
            )
        with d2:
            st.write("")
            render_legend([(r, c, f"${v/1e6:.1f}M") for r, c, v in zip(by_region["region"], colors, by_region["revenue"])])

with row1_b:
    with st.container(border=True):
        st.markdown('<div class="card-title">Map Preview</div><div class="card-sub">Revenue by province — darker shade means higher revenue</div>', unsafe_allow_html=True)
        top_region = by_region.iloc[0]
        st.markdown(
            f"""
            <div style="position:relative;">
              <div style="position:absolute; top:8px; left:8px; z-index:2; background:#14171F; color:#fff;
                          border-radius: 14px; padding: 10px 16px; box-shadow: 0 8px 20px rgba(20,23,31,0.25);">
                <div style="font-size:17px; font-weight:800;">${top_region['revenue']/1e6:.2f}M</div>
                <div style="font-size:10.5px; color:#B8BEC9;">{top_region['region']}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.plotly_chart(render_canada_map(by_region), use_container_width=True, config={"displayModeBar": False})

# --- Row 2: Details (stats + trend wave) | Category Trend (pill-labeled lines) ---
row2_a, row2_b = st.columns(2)

with row2_a:
    with st.container(border=True):
        st.markdown('<div class="card-title">Details</div><div class="card-sub">Order volume and fulfillment mix</div>', unsafe_allow_html=True)
        s1, s2, s3 = st.columns(3)
        s1.metric("Orders", f"{df['sale_id'].nunique()/1000:.1f}K")
        s2.metric("Avg order value", f"${df['revenue'].sum()/max(df['sale_id'].nunique(),1):.0f}")
        s3.metric("Online share", f"{(df[df.channel=='Online']['revenue'].sum()/max(df['revenue'].sum(),1))*100:.0f}%")
        trend = df.groupby("full_date", as_index=False)["revenue"].sum().sort_values("full_date")
        trend["smooth"] = trend["revenue"].rolling(7, min_periods=1).mean()
        fig_wave = go.Figure(go.Scatter(
            x=trend["full_date"], y=trend["smooth"], mode="lines", line=dict(color=BLUE, width=2.5, shape="spline"),
            fill="tozeroy", fillcolor="rgba(59,130,246,0.10)",
        ))
        peak = trend.loc[trend["smooth"].idxmax()]
        first_val = trend["smooth"].iloc[0]
        delta_pct = ((peak["smooth"] - first_val) / first_val) * 100 if first_val else 0
        fig_wave.add_annotation(
            x=peak["full_date"], y=peak["smooth"], text=f"<b>${peak['smooth']/1000:.0f}K</b>  <span style='color:#86EFAC'>+{delta_pct:.0f}%</span>",
            showarrow=True, arrowhead=0, arrowcolor="#14171F", ax=0, ay=-38,
            font=dict(size=11, color="#fff", family="Plus Jakarta Sans, sans-serif"),
            bgcolor="#14171F", borderpad=7,
        )
        st.plotly_chart(style_fig(fig_wave, height=180), use_container_width=True, config={"displayModeBar": False})

with row2_b:
    with st.container(border=True):
        st.markdown('<div class="card-title">Category Revenue Trend</div><div class="card-sub">Monthly revenue for the top 3 categories</div>', unsafe_allow_html=True)
        top3_cats = df.groupby("category")["revenue"].sum().sort_values(ascending=False).head(3).index.tolist()
        monthly_cat = (
            df[df["category"].isin(top3_cats)]
            .groupby(["month", "month_name", "category"], as_index=False)["revenue"].sum()
            .sort_values("month")
        )
        fig_lines = go.Figure()
        line_colors = [BLUE, GREEN, ORANGE]
        top_cat_name = top3_cats[0]
        top_cat_sub = monthly_cat[monthly_cat["category"] == top_cat_name]
        peak_month = top_cat_sub.loc[top_cat_sub["revenue"].idxmax()] if len(top_cat_sub) else None
        for cat, color in zip(top3_cats, line_colors):
            sub = monthly_cat[monthly_cat["category"] == cat]
            fig_lines.add_trace(go.Scatter(
                x=sub["month_name"], y=sub["revenue"], mode="lines", name=cat,
                line=dict(color=color, width=2.5, shape="spline"),
            ))
            if len(sub):
                last = sub.iloc[-1]
                fig_lines.add_annotation(
                    x=last["month_name"], y=last["revenue"], text=f"  {cat}  ", showarrow=False,
                    font=dict(size=10, color="#fff", family="Plus Jakarta Sans, sans-serif"), bgcolor=color, borderpad=4, xanchor="left",
                )
        if peak_month is not None:
            fig_lines.add_annotation(
                x=peak_month["month_name"], y=peak_month["revenue"],
                text=f"<b>${peak_month['revenue']/1000:.0f}K</b> peak",
                showarrow=True, arrowhead=0, arrowcolor="#14171F", ax=0, ay=-32,
                font=dict(size=10.5, color="#fff", family="Plus Jakarta Sans, sans-serif"),
                bgcolor="#14171F", borderpad=6,
            )
        st.plotly_chart(style_fig(fig_lines, height=250), use_container_width=True, config={"displayModeBar": False})

# --- Row 3: Product performance ---
row3_a, row3_b = st.columns(2)
with row3_a:
    with st.container(border=True):
        st.markdown('<div class="card-title">Top 10 Products</div><div class="card-sub">By total revenue in the selected period</div>', unsafe_allow_html=True)
        top_products = (
            df.groupby("product_name", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False).head(10)
        )
        fig_top = px.bar(top_products, x="revenue", y="product_name", orientation="h", color_discrete_sequence=[BLUE])
        fig_top.update_layout(yaxis={"categoryorder": "total ascending"}, yaxis_title=None, xaxis_title=None)
        st.plotly_chart(style_fig(fig_top, height=340), use_container_width=True, config={"displayModeBar": False})
with row3_b:
    with st.container(border=True):
        st.markdown('<div class="card-title">Revenue by Category</div><div class="card-sub">All categories, full period</div>', unsafe_allow_html=True)
        by_category = df.groupby("category", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
        fig_cat = px.bar(by_category, x="category", y="revenue", color="category", color_discrete_sequence=PALETTE)
        fig_cat.update_layout(xaxis_title=None, yaxis_title=None)
        st.plotly_chart(style_fig(fig_cat, height=340), use_container_width=True, config={"displayModeBar": False})

# --- Row 4: Store leaderboard + Customer segments ---
with st.container(border=True):
    st.markdown('<div class="card-title">Store Leaderboard</div><div class="card-sub">All stores, ranked by revenue</div>', unsafe_allow_html=True)
    store_perf = (
        df.groupby(["store_name", "region", "channel"], as_index=False)
        .agg(revenue=("revenue", "sum"), orders=("sale_id", "nunique"))
        .sort_values("revenue", ascending=False)
    )
    st.dataframe(store_perf, use_container_width=True, hide_index=True)

row4_a, row4_b = st.columns(2)
linked = df[df["customer_id"].notna()]
with row4_a:
    with st.container(border=True):
        st.markdown('<div class="card-title">Revenue by Customer Segment</div>', unsafe_allow_html=True)
        by_segment = linked.groupby("segment", as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
        seg_colors = PALETTE[: len(by_segment)]
        e1, e2 = st.columns([1, 1])
        with e1:
            st.plotly_chart(
                donut_with_center(by_segment["segment"], by_segment["revenue"], seg_colors, f"${linked['revenue'].sum()/1e6:.1f}M", "Identified revenue"),
                use_container_width=True, config={"displayModeBar": False},
            )
        with e2:
            st.write("")
            render_legend([(s, c, f"${v/1e6:.1f}M") for s, c, v in zip(by_segment["segment"], seg_colors, by_segment["revenue"])])
with row4_b:
    with st.container(border=True):
        st.markdown('<div class="card-title">Identified vs. Walk-in Revenue</div>', unsafe_allow_html=True)
        walk_in_revenue = df[df["customer_id"].isna()]["revenue"].sum()
        wtypes = ["Identified customer", "Walk-in (no CRM link)"]
        wvals = [linked["revenue"].sum(), walk_in_revenue]
        wcolors = [BLUE, GRAY]
        f1, f2 = st.columns([1, 1])
        with f1:
            st.plotly_chart(
                donut_with_center(wtypes, wvals, wcolors, f"{(linked['revenue'].sum()/max(df['revenue'].sum(),1))*100:.0f}%", "Identified"),
                use_container_width=True, config={"displayModeBar": False},
            )
        with f2:
            st.write("")
            render_legend([(t, c, f"${v/1e6:.1f}M") for t, c, v in zip(wtypes, wcolors, wvals)])

st.caption(
    "Data source: SQLite star-schema warehouse (warehouse/warehouse.db), rebuilt by src/pipeline.py "
    "from 3 upstream systems (POS CSV export, cloud CRM JSON, ERP relational source)."
)
