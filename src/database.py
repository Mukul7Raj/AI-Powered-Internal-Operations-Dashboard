"""SQLite database initialization, seeding, and analytical SQL queries."""

from __future__ import annotations

import os
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = Path(os.getenv("DB_PATH", PROJECT_ROOT / "data" / "ops_dashboard.db"))
SCHEMA_PATH = PROJECT_ROOT / "db" / "schema.sql"


def get_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Return a SQLite connection with foreign keys enabled."""
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[Path | str] = None) -> Path:
    """Initialize database tables from schema.sql."""
    target = Path(db_path) if db_path else DEFAULT_DB_PATH
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(target) as conn:
        conn.executescript(schema_sql)
    return target


def seed_sample_data(db_path: Optional[Path | str] = None, force: bool = False, days: int = 35) -> bool:
    """Populate the database with realistic internal operations telemetry.

    Returns True if seeding ran, False if data already existed and force=False.
    """
    target = init_db(db_path)
    with get_connection(target) as conn:
        existing = conn.execute("SELECT COUNT(*) FROM workflows").fetchone()[0]
        if existing > 0 and not force:
            return False

        if force:
            conn.executescript(
                "DELETE FROM automated_reports; DELETE FROM workflow_runs; DELETE FROM workflows;"
            )

        workflows = [
            ("Order Fulfillment Sync", "Supply Chain", "A. Rivera", 18.0, 45.0),
            ("Invoice Reconciliation", "Finance Ops", "M. Chen", 25.0, 60.0),
            ("Customer Onboarding ETL", "Customer Ops", "S. Patel", 15.0, 35.0),
            ("Inventory Reorder Check", "Supply Chain", "J. Kim", 12.0, 30.0),
            ("Support Ticket Triage", "Customer Ops", "L. Gomez", 10.0, 40.0),
            ("Partner EDI Dispatch", "Platform Ops", "D. Brooks", 22.0, 50.0),
        ]
        conn.executemany(
            """
            INSERT INTO workflows (name, team, owner, sla_target_minutes, manual_report_minutes_saved)
            VALUES (?, ?, ?, ?, ?)
            """,
            workflows,
        )

        workflow_rows = conn.execute(
            "SELECT workflow_id, name, sla_target_minutes FROM workflows"
        ).fetchall()

        rng = random.Random(42)
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        runs_to_insert = []

        for day_offset in range(days, -1, -1):
            day = now - timedelta(days=day_offset)
            is_recent_spike = day_offset <= 2
            for wf in workflow_rows:
                wf_id = wf["workflow_id"]
                name = wf["name"]
                sla = wf["sla_target_minutes"]
                runs_today = rng.randint(4, 7)

                for slot in range(runs_today):
                    ts = day - timedelta(hours=rng.randint(0, 20), minutes=rng.randint(0, 59))
                    base_duration = sla * rng.uniform(0.45, 0.85)
                    fail_prob = 0.04
                    delay_prob = 0.07

                    # Inject realistic operational anomalies in the most recent window
                    if is_recent_spike and name == "Invoice Reconciliation":
                        fail_prob = 0.34
                        base_duration *= 1.65
                    elif is_recent_spike and name == "Order Fulfillment Sync":
                        delay_prob = 0.30
                        base_duration *= 1.45

                    roll = rng.random()
                    if roll < fail_prob:
                        status = "failed"
                        duration = round(base_duration * rng.uniform(1.1, 1.5), 2)
                        error_code = rng.choice(["ERR_TIMEOUT", "ERR_SQL_LOCK", "ERR_API_502"])
                        items = rng.randint(20, 120)
                    elif roll < fail_prob + delay_prob:
                        status = "delayed"
                        duration = round(sla * rng.uniform(1.05, 1.45), 2)
                        error_code = "WARN_SLA_DRIFT"
                        items = rng.randint(150, 480)
                    else:
                        status = "success"
                        duration = round(base_duration, 2)
                        error_code = None
                        items = rng.randint(180, 620)

                    # Include occasional missing telemetry for ETL cleaning demonstration
                    if rng.random() < 0.025:
                        duration = None

                    sla_breached = 1 if (duration is not None and duration > sla) or status == "delayed" else 0
                    runs_to_insert.append(
                        (
                            wf_id,
                            ts.strftime("%Y-%m-%d %H:%M:%S"),
                            status,
                            duration,
                            items,
                            sla_breached,
                            error_code,
                        )
                    )

        conn.executemany(
            """
            INSERT INTO workflow_runs (
                workflow_id, run_timestamp, status, duration_minutes,
                items_processed, sla_breached, error_code
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            runs_to_insert,
        )
    return True


def _build_filter_clause(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
) -> tuple[str, list]:
    clauses = ["1=1"]
    params: list = []

    if start_date:
        clauses.append("date(r.run_timestamp) >= date(?)")
        params.append(start_date)
    if end_date:
        clauses.append("date(r.run_timestamp) <= date(?)")
        params.append(end_date)
    if teams:
        placeholders = ",".join("?" for _ in teams)
        clauses.append(f"w.team IN ({placeholders})")
        params.extend(teams)
    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        clauses.append(f"r.status IN ({placeholders})")
        params.extend(statuses)

    return " AND ".join(clauses), params


def fetch_filter_options(db_path: Optional[Path | str] = None) -> dict:
    """Return available teams, statuses, and date bounds from SQL."""
    with get_connection(db_path) as conn:
        teams = [
            row["team"]
            for row in conn.execute("SELECT DISTINCT team FROM workflows ORDER BY team").fetchall()
        ]
        bounds = conn.execute(
            "SELECT MIN(date(run_timestamp)) AS min_d, MAX(date(run_timestamp)) AS max_d FROM workflow_runs"
        ).fetchone()
    return {
        "teams": teams,
        "statuses": ["success", "delayed", "failed"],
        "min_date": bounds["min_d"],
        "max_date": bounds["max_d"],
    }


def fetch_runs(
    db_path: Optional[Path | str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Query joined workflow runs and workflow metadata from SQL."""
    where_sql, params = _build_filter_clause(start_date, end_date, teams, statuses)
    query = f"""
        SELECT
            r.run_id,
            w.workflow_id,
            w.name AS workflow_name,
            w.team,
            w.owner,
            w.sla_target_minutes,
            w.manual_report_minutes_saved,
            r.run_timestamp,
            r.status,
            r.duration_minutes,
            r.items_processed,
            r.sla_breached,
            r.error_code
        FROM workflow_runs r
        JOIN workflows w ON r.workflow_id = w.workflow_id
        WHERE {where_sql}
        ORDER BY r.run_timestamp DESC
    """
    with get_connection(db_path) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["run_timestamp"] = pd.to_datetime(df["run_timestamp"])
    return df


def fetch_kpis(
    db_path: Optional[Path | str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
) -> dict:
    """Compute core operational KPIs directly in SQL."""
    where_sql, params = _build_filter_clause(start_date, end_date, teams, statuses)
    query = f"""
        SELECT
            COUNT(*) AS total_runs,
            COALESCE(SUM(CASE WHEN r.status = 'success' THEN 1 ELSE 0 END), 0) AS success_runs,
            COALESCE(SUM(CASE WHEN r.status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_runs,
            COALESCE(SUM(CASE WHEN r.sla_breached = 1 THEN 1 ELSE 0 END), 0) AS sla_breaches,
            COALESCE(ROUND(AVG(r.duration_minutes), 2), 0.0) AS avg_duration_min,
            COALESCE(SUM(r.items_processed), 0) AS total_items,
            COALESCE(ROUND(SUM(w.manual_report_minutes_saved) / 60.0 * 0.12, 1), 0.0) AS est_hours_saved
        FROM workflow_runs r
        JOIN workflows w ON r.workflow_id = w.workflow_id
        WHERE {where_sql}
    """
    with get_connection(db_path) as conn:
        row = conn.execute(query, params).fetchone()

    total = row["total_runs"] or 0
    success_rate = round((row["success_runs"] / total) * 100, 1) if total else 0.0
    sla_compliance = round(((total - row["sla_breaches"]) / total) * 100, 1) if total else 0.0

    return {
        "total_runs": total,
        "success_runs": row["success_runs"],
        "failed_runs": row["failed_runs"],
        "success_rate": success_rate,
        "sla_compliance": sla_compliance,
        "avg_duration_min": row["avg_duration_min"],
        "total_items": row["total_items"],
        "est_hours_saved": row["est_hours_saved"],
    }


def fetch_daily_metrics(
    db_path: Optional[Path | str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Aggregate daily throughput, failures, and average duration in SQL."""
    where_sql, params = _build_filter_clause(start_date, end_date, teams, statuses)
    query = f"""
        SELECT
            date(r.run_timestamp) AS run_date,
            COUNT(*) AS total_runs,
            SUM(CASE WHEN r.status = 'success' THEN 1 ELSE 0 END) AS success_runs,
            SUM(CASE WHEN r.status = 'delayed' THEN 1 ELSE 0 END) AS delayed_runs,
            SUM(CASE WHEN r.status = 'failed' THEN 1 ELSE 0 END) AS failed_runs,
            ROUND(AVG(r.duration_minutes), 2) AS avg_duration_min,
            SUM(r.items_processed) AS items_processed
        FROM workflow_runs r
        JOIN workflows w ON r.workflow_id = w.workflow_id
        WHERE {where_sql}
        GROUP BY date(r.run_timestamp)
        ORDER BY run_date ASC
    """
    with get_connection(db_path) as conn:
        return pd.read_sql_query(query, conn, params=params)


def fetch_workflow_summary(
    db_path: Optional[Path | str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    teams: Optional[list[str]] = None,
    statuses: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Aggregate workflow-level reliability and SLA metrics in SQL."""
    where_sql, params = _build_filter_clause(start_date, end_date, teams, statuses)
    query = f"""
        SELECT
            w.name AS workflow_name,
            w.team,
            w.owner,
            w.sla_target_minutes,
            COUNT(*) AS total_runs,
            ROUND(100.0 * SUM(CASE WHEN r.status = 'success' THEN 1 ELSE 0 END) / COUNT(*), 1) AS success_rate_pct,
            SUM(CASE WHEN r.status = 'failed' THEN 1 ELSE 0 END) AS failed_runs,
            SUM(r.sla_breached) AS sla_breaches,
            ROUND(AVG(r.duration_minutes), 2) AS avg_duration_min
        FROM workflow_runs r
        JOIN workflows w ON r.workflow_id = w.workflow_id
        WHERE {where_sql}
        GROUP BY w.workflow_id
        ORDER BY failed_runs DESC, sla_breaches DESC
    """
    with get_connection(db_path) as conn:
        return pd.read_sql_query(query, conn, params=params)


def save_report_record(
    period_start: str,
    period_end: str,
    total_runs: int,
    success_rate: float,
    hours_saved: float,
    report_path: str,
    ai_summary: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> int:
    """Persist an automated report execution record into SQL."""
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO automated_reports (
                created_at, period_start, period_end, total_runs,
                success_rate, hours_saved, report_path, ai_summary
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                period_start,
                period_end,
                total_runs,
                success_rate,
                hours_saved,
                report_path,
                ai_summary,
            ),
        )
        return int(cur.lastrowid)


def fetch_recent_reports(db_path: Optional[Path | str] = None, limit: int = 10) -> pd.DataFrame:
    """Fetch recent automated report executions from SQL."""
    query = """
        SELECT report_id, created_at, period_start, period_end,
               total_runs, success_rate, hours_saved, report_path, ai_summary
        FROM automated_reports
        ORDER BY report_id DESC
        LIMIT ?
    """
    with get_connection(db_path) as conn:
        return pd.read_sql_query(query, conn, params=[limit])
