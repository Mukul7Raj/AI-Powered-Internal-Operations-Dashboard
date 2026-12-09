"""AI-Powered Internal Operations Dashboard (Streamlit + SQL + OpenAI API)."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.ai_insights import detect_anomalies, generate_ai_summary
from src.database import (
    fetch_daily_metrics,
    fetch_filter_options,
    fetch_kpis,
    fetch_recent_reports,
    fetch_runs,
    fetch_workflow_summary,
    seed_sample_data,
)
from src.reporting import generate_automated_report

load_dotenv()

st.set_page_config(
    page_title="AI-Powered Internal Operations Dashboard",
    page_icon="📊",
    layout="wide",
)

# Ensure SQLite DB exists and is populated on first run
seed_sample_data()
options = fetch_filter_options()

# --- Sidebar Controls ---
st.sidebar.title("Operations Filters")
min_d = pd.to_datetime(options["min_date"]).date()
max_d = pd.to_datetime(options["max_date"]).date()

date_range = st.sidebar.date_input("Date Range", value=(min_d, max_d), min_value=min_d, max_value=max_d)
start_date = str(date_range[0]) if isinstance(date_range, tuple) and len(date_range) == 2 else str(min_d)
end_date = str(date_range[1]) if isinstance(date_range, tuple) and len(date_range) == 2 else str(max_d)

selected_teams = st.sidebar.multiselect("Teams", options["teams"], default=options["teams"])
selected_statuses = st.sidebar.multiselect("Run Status", options["statuses"], default=options["statuses"])

st.sidebar.divider()
api_key_input = st.sidebar.text_input("OpenAI API Key (Optional)", type="password", placeholder="sk-...")
if st.sidebar.button("Reseed Demo SQL Data", use_container_width=True):
    seed_sample_data(force=True)
    st.rerun()

# --- Load SQL Metrics ---
kpis = fetch_kpis(start_date=start_date, end_date=end_date, teams=selected_teams, statuses=selected_statuses)
daily_df = fetch_daily_metrics(start_date=start_date, end_date=end_date, teams=selected_teams, statuses=selected_statuses)
wf_df = fetch_workflow_summary(start_date=start_date, end_date=end_date, teams=selected_teams, statuses=selected_statuses)
runs_df = fetch_runs(start_date=start_date, end_date=end_date, teams=selected_teams, statuses=selected_statuses)

# --- Header & KPI Row ---
st.title("AI-Powered Internal Operations Dashboard")
st.caption("Real-time workflow visibility from SQL telemetry, automated reporting, and LLM-driven anomaly insights.")

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total Workflow Runs", f"{kpis['total_runs']:,}")
c2.metric("Success Rate", f"{kpis['success_rate']}%")
c3.metric("SLA Compliance", f"{kpis['sla_compliance']}%")
c4.metric("Avg Cycle Time", f"{kpis['avg_duration_min']} min")
c5.metric("Est. Hours Saved", f"{kpis['est_hours_saved']} hrs")

st.divider()

# --- Section 1: Data-Driven Visibility (SQL -> Charts) ---
left, right = st.columns([3, 2])

with left:
    st.subheader("Daily Workflow Throughput & Failures")
    if not daily_df.empty:
        melted = daily_df.melt(
            id_vars=["run_date"],
            value_vars=["success_runs", "delayed_runs", "failed_runs"],
            var_name="Status",
            value_name="Runs",
        )
        chart = (
            alt.Chart(melted)
            .mark_bar()
            .encode(
                x=alt.X("run_date:T", title="Date"),
                y=alt.Y("Runs:Q", title="Run Count"),
                color=alt.Color(
                    "Status:N",
                    scale=alt.Scale(
                        domain=["success_runs", "delayed_runs", "failed_runs"],
                        range=["#22c55e", "#f59e0b", "#ef4444"],
                    ),
                ),
                tooltip=["run_date:T", "Status:N", "Runs:Q"],
            )
            .properties(height=300)
        )
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info("No data available for the selected filters.")

with right:
    st.subheader("Workflow Health Breakdown (SQL)")
    if not wf_df.empty:
        st.dataframe(
            wf_df[["workflow_name", "team", "success_rate_pct", "failed_runs", "avg_duration_min"]],
            use_container_width=True,
            hide_index=True,
            height=300,
        )

st.divider()

# --- Section 2: AI Anomaly Detection & LLM Summary ---
st.subheader("AI Executive Summary & Anomaly Detection")
anomalies = detect_anomalies(runs_df)

col_anom, col_ai = st.columns([2, 3])
with col_anom:
    st.markdown("**Detected Telemetry Anomalies**")
    for item in anomalies:
        st.warning(item)

with col_ai:
    if st.button("Generate AI Summary", type="primary"):
        summary_text, mode_label = generate_ai_summary(kpis, wf_df, anomalies, api_key=api_key_input)
        st.session_state["ai_summary"] = summary_text
        st.session_state["ai_mode"] = mode_label

    if "ai_summary" not in st.session_state:
        summary_text, mode_label = generate_ai_summary(kpis, wf_df, anomalies, api_key=api_key_input)
        st.session_state["ai_summary"] = summary_text
        st.session_state["ai_mode"] = mode_label

    st.caption(f"Engine: {st.session_state['ai_mode']}")
    st.markdown(st.session_state["ai_summary"])

st.divider()

# --- Section 3: Automated Reporting Pipeline ---
st.subheader("Automated Operations Reporting")
rep_col1, rep_col2 = st.columns([2, 3])

with rep_col1:
    st.write("Extract raw SQL runs, clean missing telemetry, aggregate KPIs, and export a formatted report.")
    if st.button("Run Automated Report Now"):
        result = generate_automated_report(
            start_date=start_date,
            end_date=end_date,
            teams=selected_teams,
            ai_summary=st.session_state.get("ai_summary"),
        )
        st.session_state["latest_report"] = result
        st.success(
            f"Report saved to `{result['report_path'].name}` "
            f"({result['rows_cleaned']} rows cleaned, ~{result['hours_saved']} hrs/wk saved)."
        )

    if "latest_report" in st.session_state:
        rep = st.session_state["latest_report"]
        st.download_button(
            label="Download Latest Report (.md)",
            data=rep["markdown"],
            file_name=rep["report_path"].name,
            mime="text/markdown",
        )

with rep_col2:
    st.markdown("**Recent Automated Report Runs (Logged in SQL)**")
    history_df = fetch_recent_reports(limit=5)
    if not history_df.empty:
        st.dataframe(
            history_df[["created_at", "period_start", "period_end", "total_runs", "success_rate", "hours_saved", "report_path"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("Click **Run Automated Report Now** to generate and log your first report.")
