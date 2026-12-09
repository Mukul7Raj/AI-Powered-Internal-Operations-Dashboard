"""Anomaly detection and LLM-powered executive summary via the OpenAI API."""

from __future__ import annotations

import os
from typing import Optional

import pandas as pd
from openai import OpenAI


def detect_anomalies(df: pd.DataFrame) -> list[str]:
    """Identify failure spikes, latency outliers, and SLA breaches from workflow telemetry."""
    if df.empty:
        return ["No workflow telemetry available for anomaly detection."]

    findings: list[str] = []
    recent_cutoff = df["run_timestamp"].max() - pd.Timedelta(days=3)
    recent = df[df["run_timestamp"] >= recent_cutoff]
    baseline = df[df["run_timestamp"] < recent_cutoff]

    for wf_name, group in df.groupby("workflow_name"):
        rec_g = recent[recent["workflow_name"] == wf_name]
        base_g = baseline[baseline["workflow_name"] == wf_name]
        if rec_g.empty:
            continue

        rec_fail = float((rec_g["status"] == "failed").mean() * 100)
        base_fail = float((base_g["status"] == "failed").mean() * 100) if not base_g.empty else rec_fail
        if rec_fail >= 15.0 and rec_fail > base_fail + 8.0:
            findings.append(
                f"Failure spike on **{wf_name}**: {rec_fail:.1f}% failed in the last 3 days (baseline {base_fail:.1f}%)."
            )

        rec_dur = float(rec_g["duration_minutes"].mean())
        sla = float(group["sla_target_minutes"].iloc[0])
        if rec_dur > sla * 0.95:
            findings.append(
                f"Latency drift on **{wf_name}**: avg duration {rec_dur:.1f} min vs {sla:.0f} min SLA."
            )

    if not findings:
        findings.append("All workflows are operating within normal baseline failure and SLA thresholds.")
    return findings


def generate_ai_summary(
    kpis: dict,
    workflow_summary: pd.DataFrame,
    anomalies: list[str],
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> tuple[str, str]:
    """Generate actionable insights with OpenAI, falling back cleanly if no key is configured.

    Returns (summary_markdown, mode_label).
    """
    resolved_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip()
    resolved_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    if resolved_key:
        prompt = (
            "You are an operations analytics advisor. Summarize these internal workflow metrics "
            "into 3 concise, actionable bullet points highlighting anomalies, trends, and next steps.\n\n"
            f"KPIs: {kpis}\n"
            f"Detected Anomalies: {anomalies}\n"
            f"Workflow Table:\n{workflow_summary.head(8).to_string(index=False)}"
        )
        try:
            client = OpenAI(api_key=resolved_key)
            resp = client.chat.completions.create(
                model=resolved_model,
                messages=[
                    {"role": "system", "content": "Be concise, data-driven, and action-oriented."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=280,
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                return text, f"OpenAI ({resolved_model})"
        except Exception as exc:
            fallback = _heuristic_summary(kpis, anomalies)
            return f"{fallback}\n\n_Note: OpenAI API call failed ({exc}); showed local summary._", "Local Fallback"

    return _heuristic_summary(kpis, anomalies), "Local Heuristic (Add OpenAI Key for Live LLM)"


def _heuristic_summary(kpis: dict, anomalies: list[str]) -> str:
    top_anomaly = anomalies[0] if anomalies else "No critical anomalies detected."
    return (
        f"- **Operational Health:** {kpis.get('total_runs', 0)} runs processed with "
        f"**{kpis.get('success_rate', 0)}%** success rate and **{kpis.get('sla_compliance', 0)}%** SLA compliance.\n"
        f"- **Key Anomaly:** {top_anomaly}\n"
        f"- **Recommended Action:** Prioritize root-cause triage on high-failure workflows and "
        f"leverage automated reporting (~{kpis.get('est_hours_saved', 0)} hrs/week saved) for weekly ops reviews."
    )
