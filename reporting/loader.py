"""Find and read the Transaction Report workbooks from the network share."""  
from __future__ import annotations

from loguru import logger
import re  
from pathlib import Path

import pandas as pd


FILE_GLOB = "Transaction Report - *.xlsx"  
FILE_NAME_RE = re.compile(r"^Transaction Report - \d{8}\.xlsx$", re.IGNORECASE)  
SHEET_NAME = "Sheet1"  
EXPECTED_COLUMNS = [  
    "File Name", "Invoice Number", "Group Number", "Status",  
    "Exception Type", "Exception Reason", "Start Time", "End Time",  
]


def find_report_files(reports_dir: Path) -> list[Path]:  
    """Return every report matching the naming convention, oldest first."""  
    if not reports_dir.exists():  
        raise FileNotFoundError(f"Reports directory not found or not accessible: {reports_dir}")

    # The strict regex filters out lookalikes such as "Transaction Report - 20261201 (copy).xlsx".  
    # Excel lock files ("~$Transaction Report...") don't match the glob at all.  
    files = sorted(p for p in reports_dir.glob(FILE_GLOB) if FILE_NAME_RE.match(p.name))  
    if not files:  
        raise FileNotFoundError(f"No files matching '{FILE_GLOB}' in {reports_dir}")  
    logger.info("Found {} transaction report(s)", len(files))  
    return files


def read_report(path: Path) -> pd.DataFrame:  
    """Read one workbook and confirm it has the expected columns."""  
    df = pd.read_excel(  
        path,  
        sheet_name=SHEET_NAME,  
        engine="openpyxl",  
        dtype={"Invoice Number": str, "File Name": str},  # keep IDs as text  
    )  
    df.columns = [str(c).strip() for c in df.columns]

    missing = set(EXPECTED_COLUMNS) - set(df.columns)  
    if missing:  
        raise ValueError(f"missing column(s): {sorted(missing)}")

    return df[EXPECTED_COLUMNS].copy()


def load_all_reports(reports_dir: Path) -> tuple[pd.DataFrame, list[str], list[str]]:  
    """Read every report. Returns (combined rows, files used, files skipped).

    All history is loaded, not just the last 30 days, because deduplication  
    needs to know whether an invoice already succeeded in an earlier report.  
    """  
    frames: list[pd.DataFrame] = []  
    used: list[str] = []  
    skipped: list[str] = []

    for path in find_report_files(reports_dir):  
        try:  
            frames.append(read_report(path))  
            used.append(path.name)  
        except Exception as exc:  # one bad file shouldn't kill the monthly run  
            logger.error("Skipping {}: {}", path.name, exc)  
            skipped.append(path.name)

    if not frames:  
        raise RuntimeError("No readable transaction reports were found.")

    combined = pd.concat(frames, ignore_index=True)  
    logger.info("Loaded {} row(s) from {} report(s)", len(combined), len(used))  
    return combined, used, skipped  