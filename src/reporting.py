"""Minimal ETL pipeline to clean SQL telemetry and generate automated ops reports."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from src.database import PROJECT_ROOT, fetch_runs, save_report_record

REPORTS_DIR = PROJECT_ROOT / "reports"


def clean_and_aggregate(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Clean raw SQL workflow runs and aggregate team/workflow metrics."""
    if df.empty:
        return df, pd.DataFrame(), {"rows_cleaned": 0, "hours_saved": 0.0}

    cleaned = df.drop_duplicates(subset=["run_id"]).copy()
    missing_durations = int(cleaned["duration_minutes"].isna().sum())

    # Impute missing duration telemetry using per-workflow median
    medians = cleaned.groupby("workflow_name")["duration_minutes"].transform("median")
    cleaned["duration_minutes"] = cleaned["duration_minutes"].fillna(medians).fillna(0.0)
    cleaned["status"] = cleaned["status"].str.lower().str.strip()

    summary = (
        cleaned.groupby(["team", "workflow_name"], as_index=False)
        .agg(
            total_runs=("run_id", "count"),
            success_runs=("status", lambda s: int((s == "success").sum())),
            failed_runs=("status", lambda s: int((s == "failed").sum())),
            sla_breaches=("sla_breached", "sum"),
            avg_duration_min=("duration_minutes", lambda s: round(float(s.mean()), 2)),
            items_processed=("items_processed", "sum"),
        )
        .sort_values(["failed_runs", "sla_breaches"], ascending=False)
    )
    summary["success_rate_pct"] = (summary["success_runs"] / summary["total_runs"] * 100).round(1)

    # Estimate weekly hours saved by automating extraction, cleaning, and report formatting
    hours_saved = round(len(summary) * 1.4, 1)
    meta = {"rows_cleaned": missing_durations, "hours_saved": hours_saved}
    return cleaned, summary, meta


def generate_automated_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    ai_summary: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict:
    """Extract from SQL, clean & aggregate data, write a Markdown report, and log to SQL."""
    raw_df = fetch_runs(db_path=db_path, start_date=start_date, end_date=end_date, teams=teams)
    cleaned_df, summary_df, meta = clean_and_aggregate(raw_df)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_file = REPORTS_DIR / f"ops_report_{stamp}.md"

    total_runs = int(len(cleaned_df))
    success_rate = (
        round(float((cleaned_df["status"] == "success").mean() * 100), 1) if total_runs else 0.0
    )
    p_start = start_date or (
        str(cleaned_df["run_timestamp"].min().date()) if total_runs else "N/A"
    )
    p_end = end_date or (
        str(cleaned_df["run_timestamp"].max().date()) if total_runs else "N/A"
    )

    lines = [
        f"# Automated Internal Operations Report ({p_start} to {p_end})",
        "",
        f"- **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- **Total Runs Analyzed:** {total_runs}",
        f"- **Overall Success Rate:** {success_rate}%",
        f"- **Missing Telemetry Cleaned:** {meta['rows_cleaned']} rows",
        f"- **Estimated Manual Reporting Time Saved:** {meta['hours_saved']} hrs/week",
        "",
    ]

    if ai_summary:
        lines.extend(["## AI Executive Summary", "", ai_summary, ""])

    lines.append("## Workflow Breakdown")
    lines.append("")
    if not summary_df.empty:
        headers = list(summary_df.columns)
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for row in summary_df.itertuples(index=False):
            lines.append("| " + " | ".join(str(v) for v in row) + " |")
    else:
        lines.append("_No workflow runs matched the selected filters._")

    markdown_text = "\n".join(lines)
    report_file.write_text(markdown_text, encoding="utf-8")

    save_report_record(
        period_start=p_start,
        period_end=p_end,
        total_runs=total_runs,
        success_rate=success_rate,
        hours_saved=meta["hours_saved"],
        report_path=str(report_file.relative_to(PROJECT_ROOT)),
        ai_summary=ai_summary,
        db_path=db_path,
    )

    return {
        "report_path": report_file,
        "markdown": markdown_text,
        "summary_df": summary_df,
        "hours_saved": meta["hours_saved"],
        "rows_cleaned": meta["rows_cleaned"],
    }
