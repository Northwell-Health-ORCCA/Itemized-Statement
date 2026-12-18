# Printing Itemized Statement Dashboard

Builds an executive dashboard from the bot's `Transaction Report - YYYYMMDD.xlsx` files.  
The output is one self-contained HTML file. It works offline and shows **aggregate data only, with no PHI**.

## What it shows

Covers the **last 30 days, ending yesterday** by default. `run-dashboard-scheduled.bat` covers the **previous 90 days**.  
The end date and window length (1–365 days) can be changed:  

- **Summary cards:** Total Volume, Success Rate, Failure Rate, Staged, Avg Handling Time, each compared with the previous 30 days  
- **Daily Volume & Success Rate:** stacked Success / Failed / Staged bars, a success-rate line, and a 95% target line  
- **Failure Analysis:** failures by exception type (BUSINESS / APPLICATION / PYTHON), the top 10 final failure reasons, and every failed attempt (retries included), split into recovered vs. not recovered 
- **Average Handling Time:** daily average seconds per completed bot attempt
- Days with no transactions are left off the charts, so trend lines are continuous. Summary cards still cover the full 30 days.

## Setup

1. Add these to `.env`. **Don't put quotes around the paths.**  
   ```dotenv  
   DASHBOARD_REPORTS_DIR = \\server\share\path\to\Transaction Reports  
   DASHBOARD_OUTPUT_DIR = \\server\share\path\to\Dashboards 
   DASHBOARD_COPY_DIR = C:\Users\<you>\Northwell Health\<Site> - Documents\<Folder>
   `DASHBOARD_COPY_DIR` is optional (separate multiple folders with `;`). It's only used with `--copy`.
   ```  
2. Install the dependencies: `uv sync`

## Usage

Run these from the repo root:

```powershell  
uv run itemized-dashboard                                        # last 30 days ending yesterday  
uv run itemized-dashboard --end-date 2026-11-30                  # 30 days ending Nov 30  
uv run itemized-dashboard --window-days 90                       # last 90 days ending yesterday  
uv run itemized-dashboard --output-dir .                         # local test copy (overrides .env)  
uv run itemized-dashboard --window-days 90 --copy                # what run-dashboard-scheduled.bat runs
```

The output file is `Printing_Itemized_Statement_Dashboard_YYYYMMDD_Nd.html`, where the date is the last day of the window and `N` is the window length.

**Batch files** (repo root; double-click to run):  
- `run-dashboard-local.bat`: prompts for an end date and window length, and saves the dashboard next to the `.bat`.  
- `run-dashboard-scheduled.bat`: no prompts. Builds the previous 90 days ending yesterday, saves the dated file to  
  `DASHBOARD_OUTPUT_DIR` (kept for audit), and overwrites `Printing_Itemized_Statement_Dashboard_Latest.html` in  
  `DASHBOARD_COPY_DIR`, so a bookmark always opens the latest dashboard. Retries up to 4 times, 15 minutes apart, on failure.   

The output file is `Printing_Itemized_Statement_Dashboard_YYYYMMDD.html`, where the date is the last day of the window.

**Scheduled run:** Task Scheduler runs `run-dashboard.bat` monthly, on day 1.

## Metric rules

| Metric | Definition |  
|---|---|  
| Transaction date | Taken from `Start Time` |  
| Volume | Unique invoices. If an invoice has several attempts, the best outcome counts: **SUCCESS > FAILED > STAGED** |  
| Success / Failure Rate | SUCCESS ÷ (SUCCESS + FAILED). STAGED is left out |  
| Failed attempts | Every failed attempt, retries included. "Recovered" = the invoice succeeded later in the period |
| Avg Handling Time | Mean of `End Time − Start Time` across all completed attempts, retries included |  
| Failure reason | The exception class name (e.g., `TimeoutException`). For other messages: the text before the first `:`, with long numbers masked |
| `Could not copy dashboard to ...` | The folder doesn't exist, isn't synced to this PC, or can't be written to. The dated file in `DASHBOARD_OUTPUT_DIR` was still saved |  
| `Latest` file saved but not in SharePoint | Check the OneDrive icon in the taskbar. It uploads only while OneDrive is running and signed in |  
| `--copy was requested but DASHBOARD_COPY_DIR is not set` | Add the key to `.env` |  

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
| `run-dashboard-scheduled.bat` fails | Logs are in `reporting/logs/`. Use UNC paths, not mapped drives, in `.env` | 
| `Skipping <file>` in the log | That report couldn't be read (wrong sheet name or missing columns) |  
| `Dropping N row(s) with no Start Time` | Those rows can't be placed on a date, so they're left out of the counts |  
| The page takes a moment to load | Normal. Plotly is embedded in the file (several MB) so it works offline. Opening a local copy is faster |  