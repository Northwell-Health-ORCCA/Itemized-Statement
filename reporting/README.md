# Printing Itemized Statement Dashboard

Builds an executive dashboard from the bot's `Transaction Report - YYYYMMDD.xlsx` files.  
The output is one self-contained HTML file. It works offline and shows **aggregate data only, with no PHI**.

## What it shows

Covers the **last 30 days, ending yesterday**:

- **Summary cards:** Total Volume, Success Rate, Failure Rate, Staged, Avg Handling Time, each compared with the previous 30 days  
- **Daily Volume & Success Rate:** stacked Success / Failed / Staged bars, a success-rate line, and a 95% target line  
- **Failure Analysis:** failures by exception type (BUSINESS / APPLICATION / PYTHON) and the top 10 failure reasons  
- **Average Handling Time:** daily average seconds per completed bot attempt
- Days with no transactions are left off the charts, so trend lines are continuous. Summary cards still cover the full 30 days.

## Setup

1. Add these to `.env`. **Don't put quotes around the paths.**  
   ```dotenv  
   DASHBOARD_REPORTS_DIR = \\server\share\path\to\Transaction Reports  
   DASHBOARD_OUTPUT_DIR = \\server\share\path\to\Dashboards  
   ```  
2. Install the dependencies: `uv sync`

## Usage

Run these from the repo root:

```powershell  
uv run itemized-dashboard                         # last 30 days ending yesterday  
uv run itemized-dashboard --end-date 2026-11-30   # rebuild a past window  
uv run itemized-dashboard --output-dir .          # local test copy (overrides .env)  
```

The output file is `Printing_Itemized_Statement_Dashboard_YYYYMMDD.html`, where the date is the last day of the window.

**Scheduled run:** Task Scheduler runs `run-dashboard.bat` monthly, on day 1.

## Metric rules

| Metric | Definition |  
|---|---|  
| Transaction date | Taken from `Start Time` |  
| Volume | Unique invoices. If an invoice has several attempts, the best outcome counts: **SUCCESS > FAILED > STAGED** |  
| Success / Failure Rate | SUCCESS ÷ (SUCCESS + FAILED). STAGED is left out |  
| Avg Handling Time | Mean of `End Time − Start Time` across all completed attempts, retries included |  
| Failure reason | The exception class name (e.g., `TimeoutException`). For other messages: the text before the first `:`, with long numbers masked |

Invoice numbers are used in memory only, to deduplicate. They never appear in the output.

## Configuration

Display settings are constants in `reporting/settings.py`: title, `window_days` (30), `target_success_rate` (95.0) and `top_n_reasons` (10).

## Project layout

```  
reporting/  
├── __main__.py      # CLI entry point (itemized-dashboard)  
├── settings.py      # .env paths + display settings  
├── loader.py        # finds and reads the report files  
├── transform.py     # cleaning, deduplication, failure-reason grouping, PHI masking  
├── metrics.py       # KPIs and daily totals  
├── charts.py        # Plotly charts (Northwell report palette)  
├── render.py        # fills the HTML template  
└── templates/dashboard.html.j2  
```

## Tests

```powershell  
uv run pytest tests/test_reporting.py  
```

These cover deduplication, the success-rate calculation, PHI masking and a full render.  
`test_dashboard_matches_bot_enums` fails if `ItemStatus` or `ExceptionType` change in `db/`. If it does, update `reporting/transform.py` to match.

## Troubleshooting

| Problem | Check |  
|---|---|  
| File saved in the wrong place | Was `--output-dir` passed? Without it, the file goes to `DASHBOARD_OUTPUT_DIR` |  
| `... is not set` error | The key is missing from `.env` |  
| Scheduled run fails | Logs are in `reporting/logs/`. Use UNC paths, not mapped drives. Run the task under an account that can reach the share |  
| `Skipping <file>` in the log | That report couldn't be read (wrong sheet name or missing columns) |  
| `Dropping N row(s) with no Start Time` | Those rows can't be placed on a date, so they're left out of the counts |  
| The page takes a moment to load | Normal. Plotly is embedded in the file (several MB) so it works offline. Opening a local copy is faster |  