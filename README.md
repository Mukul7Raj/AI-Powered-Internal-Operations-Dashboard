# AI-Powered Internal Operations Dashboard

A lightweight operations analytics and automated reporting dashboard built with **Python, Streamlit, SQL (SQLite), and the OpenAI API** to give operations teams real-time workflow visibility, automated reporting, and LLM-powered anomaly summaries.

## Key Capabilities

- **Data-Driven SQL Dashboard:** Connects a Streamlit frontend (`app.py`) to a relational SQLite database (`db/schema.sql`, `src/database.py`) to track workflow throughput, SLA compliance, failure rates, and cycle times across teams.
- **Automated Manual Reporting:** Python ETL module (`src/reporting.py`) extracts raw SQL telemetry, cleans missing records, aggregates team KPIs, exports formatted Markdown reports to `reports/`, and logs execution history back to SQL.
- **AI Anomaly & Trend Insights:** Combines statistical baseline checks with the OpenAI API (`src/ai_insights.py`) to surface failure spikes, SLA drift, and actionable recommendations (includes a local heuristic fallback when no API key is configured).

## Project Structure

```text
├── app.py                  # Streamlit dashboard UI
├── db/
│   └── schema.sql          # Relational SQLite schema (workflows, runs, reports)
├── src/
│   ├── database.py         # SQL initialization, seeding & analytical queries
│   ├── reporting.py        # Automated ETL cleaning & Markdown report generator
│   └── ai_insights.py      # Anomaly detection & OpenAI API summary engine
├── requirements.txt
└── .env.example
```

## Quickstart

```bash
pip install -r requirements.txt
cp .env.example .env        # Optional: add OPENAI_API_KEY for live LLM summaries
streamlit run app.py
```
