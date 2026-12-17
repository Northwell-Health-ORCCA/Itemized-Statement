"""Build the Printing Itemized Statement Dashboard.

Run from the repository root:  
    uv run itemized-dashboard                         # last 30 days ending yesterday  
    uv run itemized-dashboard --end-date 2026-11-30   # rebuild a past window  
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:  
    parser = argparse.ArgumentParser(  
        prog="itemized-dashboard",  
        description="Build the Printing Itemized Statement Dashboard.",  
    )  
    parser.add_argument("--end-date", type=date.fromisoformat,  
                        help="Last day of the window (YYYY-MM-DD). Defaults to yesterday.")  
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
        period = make_period(end_date, settings.window_days)  
        logger.info("Reporting window: {}", period.label)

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
        out_file = output_dir / f"Printing_Itemized_Statement_Dashboard_{end_date:%Y%m%d}.html"  
        out_file.write_text(html, encoding="utf-8")  
        logger.info("Dashboard written to {}", out_file)  
        return 0

    except Exception:  
        # A non-zero exit code makes Task Scheduler show the run as failed.  
        logger.exception("Dashboard build failed")  
        return 1


if __name__ == "__main__":  
    sys.exit(cli())  