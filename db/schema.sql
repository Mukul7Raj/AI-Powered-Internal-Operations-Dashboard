-- Relational SQLite schema for the Internal Operations Dashboard

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    team TEXT NOT NULL,
    owner TEXT NOT NULL,
    sla_target_minutes REAL NOT NULL,
    manual_report_minutes_saved REAL NOT NULL DEFAULT 35.0
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_id INTEGER NOT NULL,
    run_timestamp TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('success', 'failed', 'delayed')),
    duration_minutes REAL,
    items_processed INTEGER NOT NULL DEFAULT 0,
    sla_breached INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    FOREIGN KEY (workflow_id) REFERENCES workflows (workflow_id)
);

CREATE TABLE IF NOT EXISTS automated_reports (
    report_id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    total_runs INTEGER NOT NULL,
    success_rate REAL NOT NULL,
    hours_saved REAL NOT NULL,
    report_path TEXT NOT NULL,
    ai_summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_timestamp ON workflow_runs (run_timestamp);
CREATE INDEX IF NOT EXISTS idx_runs_workflow ON workflow_runs (workflow_id);
