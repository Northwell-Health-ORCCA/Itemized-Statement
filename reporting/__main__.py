"""Build the Printing Itemized Statement Dashboard.

Run from the repository root:  
    uv run itemized-dashboard                                         # last 30 days ending yesterday  
    uv run itemized-dashboard --end-date 2026-11-30                   # 30 days ending Nov 30  
    uv run itemized-dashboard --window-days 90                        # last 90 days ending yesterday  
    uv run itemized-dashboard --end-date 2026-11-30 --window-days 90  # both  
"""  
from __future__ import annotations

import argparse  
import sys  
from datetime import date, timedelta  
from pathlib import Path

from loguru import logger

from .loader import load_all_reports  
from .metrics import build_dashboard_data, make_period  
from .render import render_dashboard  
from .settings import load_settings  
from .transform import prepare_attempts

LOG_DIR = Path(__file__).resolve().parent / "logs"

# Upper limit: chart labels have no year, so a window over 365 days would repeat labels.  
MAX_WINDOW_DAYS = 365


def _window_days(value: str) -> int:  
    """argparse type for --window-days. Raising ArgumentTypeError makes argparse exit with code 2."""  
    try:  
        days = int(value)  
    except ValueError:  
        raise argparse.ArgumentTypeError(f"must be a whole number, got {value!r}") from None  
    if not 1 <= days <= MAX_WINDOW_DAYS:  
        raise argparse.ArgumentTypeError(f"must be between 1 and {MAX_WINDOW_DAYS}, got {days}")  
    return days


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:  
    parser = argparse.ArgumentParser(  
        prog="itemized-dashboard",  
        description="Build the Printing Itemized Statement Dashboard.",  
    )  
    parser.add_argument("--end-date", type=date.fromisoformat,  
                        help="Last day of the window (YYYY-MM-DD). Defaults to yesterday.")  
    parser.add_argument("--window-days", type=_window_days,  
                        help=f"Length of the window in days (1-{MAX_WINDOW_DAYS}). "  
                             "Defaults to window_days in settings.py (30).")  
    parser.add_argument("--output-dir", type=Path,  
                        help="Override DASHBOARD_OUTPUT_DIR from .env.")  
    return parser.parse_args(argv)


def setup_logging() -> None:  
    # loguru logs to the console by default; this adds a rotating file log as well.  
    logger.add(LOG_DIR / "dashboard_{time:YYYYMMDD}.log",  
               level="INFO", rotation="10 MB", retention=12, encoding="utf-8")


def cli(argv: list[str] | None = None) -> int:  
    setup_logging()  
    args = parse_args(argv)

    try:  
        settings = load_settings()  
        output_dir = args.output_dir or settings.output_dir

        end_date = args.end_date or (date.today() - timedelta(days=1))  
        window_days = args.window_days or settings.window_days  
        period = make_period(end_date, window_days)  
        logger.info("Reporting window: {} ({} days)", period.label, window_days)

        raw, used, skipped = load_all_reports(settings.reports_dir)  
        attempts = prepare_attempts(raw)  
        data = build_dashboard_data(attempts, period, top_n=settings.top_n_reasons)

        html = render_dashboard(  
            data,  
            title=settings.title,  
            target=settings.target_success_rate,  
            reports_used=used,  
            reports_skipped=skipped,  
        )

        output_dir.mkdir(parents=True, exist_ok=True)  
        out_file = output_dir / f"Printing_Itemized_Statement_Dashboard_{end_date:%Y%m%d}_{window_days}d.html"  
        out_file.write_text(html, encoding="utf-8")  
        logger.info("Dashboard written to {}", out_file)  
        return 0

    except Exception:  
        # A non-zero exit code lets the .bat retry loop notice the failure.  
        logger.exception("Dashboard build failed")  
        return 1


if __name__ == "__main__":  
    sys.exit(cli())  