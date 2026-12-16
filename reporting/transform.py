"""Clean raw report rows into analysis-ready 'attempts' and dedupe invoices."""  
from __future__ import annotations

from loguru import logger
import re

import pandas as pd


STATUSES = ("SUCCESS", "FAILED", "STAGED")  
STATUS_PRIORITY = {status: rank for rank, status in enumerate(STATUSES)}  # lower rank wins  
COMPLETED_STATUSES = ("SUCCESS", "FAILED")  
KNOWN_EXCEPTION_TYPES = ("BUSINESS", "APPLICATION", "PYTHON")

# Matches Python/Selenium class names such as "ElementClickInterceptedException"  
# or "selenium.common.exceptions.TimeoutException" (the regex grabs the class part).  
_ERROR_CLASS_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*(?:Exception|Error))\b")  
_LONG_NUMBER_RE = re.compile(r"\d{4,}")  # safety net: mask anything ID-like  
_MAX_REASON_LEN = 60


def _strip_enum_prefix(series: pd.Series) -> pd.Series:  
    """'ItemStatus.SUCCESS' -> 'SUCCESS', 'ExceptionType.PYTHON' -> 'PYTHON'."""  
    return series.astype("string").str.strip().str.split(".").str[-1].str.upper()


def categorize_reason(reason: object) -> str:  
    """Reduce a raw exception reason to a short, PHI-safe category label.

    1. If the first line has an exception class name, use only that.  
    2. Otherwise (likely BUSINESS/APPLICATION messages), keep the text before  
       the first ':' or ';', mask long digit runs, and truncate.  
    """  
    # Anything that isn't a non-empty string (None, NaN, pd.NA, "") counts as missing.  
    # isinstance() also narrows the type to str for Pylance below this point.  
    if not isinstance(reason, str) or not reason.strip():  
        return "Unspecified"

    first_line = reason.strip().splitlines()[0]  

    first_line = str(reason).strip().splitlines()[0]  
    match = _ERROR_CLASS_RE.search(first_line)  
    if match:  
        return match.group(1)

    short = re.split(r"[:;]", first_line, maxsplit=1)[0].strip()  
    short = _LONG_NUMBER_RE.sub("####", short)  
    if len(short) > _MAX_REASON_LEN:  
        short = short[: _MAX_REASON_LEN - 1].rstrip() + "…"  
    return short or "Unspecified"


def prepare_attempts(raw: pd.DataFrame) -> pd.DataFrame:  
    """Normalize types and values. One row = one bot attempt."""  
    df = raw.copy()

    df["Status"] = _strip_enum_prefix(df["Status"])  
    df["Exception Type"] = _strip_enum_prefix(df["Exception Type"])  
    # Blank invoice numbers become <NA> so they're treated as missing in dedupe.  
    invoice = df["Invoice Number"].astype("string").str.strip()  
    df["Invoice Number"] = invoice.mask(invoice == "")    
    for col in ("Start Time", "End Time"):  
        df[col] = pd.to_datetime(df[col], errors="coerce", format="mixed")

    bad_status = ~df["Status"].isin(STATUSES)  
    if bad_status.any():  
        logger.warning(
            "Dropping {} row(s) with unrecognized status: {}", 
            int(bad_status.sum()), sorted(df.loc[bad_status, "Status"].dropna().unique())
        )
        df = df[~bad_status]

    no_start = df["Start Time"].isna()  
    if no_start.any():  
        logger.warning(
            "Dropping {} row(s) with no Start Time (by status: {})",
            int(no_start.sum()), df.loc[no_start, "Status"].value_counts().to_dict()
        )
        df = df[~no_start]

    # Pin to nanosecond precision: pandas 3 may infer microseconds from Excel,  
    # and the daily date range used later for reindexing is nanoseconds.  
    df["Transaction Date"] = df["Start Time"].dt.normalize().astype("datetime64[ns]")  

    seconds = (df["End Time"] - df["Start Time"]).dt.total_seconds()  
    df["Handling Seconds"] = seconds.where(seconds >= 0)  # discard clock glitches

    failed = df["Status"] == "FAILED"  
    df["Failure Reason"] = pd.Series(pd.NA, index=df.index, dtype="string")  
    df.loc[failed, "Failure Reason"] = df.loc[failed, "Exception Reason"].map(categorize_reason)

    # Raw reason text and Group Number are not needed downstream, so drop them here.  
    return df.drop(columns=["Exception Reason", "Group Number"]).reset_index(drop=True)


def dedupe_invoices(attempts: pd.DataFrame) -> pd.DataFrame:  
    """Keep one row per invoice: SUCCESS > FAILED > STAGED.

    If an invoice has several attempts with the winning status, the most recent  
    one is kept. Rows with no invoice number can't be deduped and pass through.  
    """  
    has_id = attempts["Invoice Number"].notna()  
    keyed = attempts[has_id].assign(_priority=lambda d: d["Status"].map(STATUS_PRIORITY))

    winners = (  
        keyed.sort_values(["Invoice Number", "_priority", "Start Time"], ascending=[True, True, False])  
        .drop_duplicates("Invoice Number", keep="first")  
        .drop(columns="_priority")  
    )

    if (~has_id).any():  
        logger.warning("{} row(s) have no Invoice Number and were not deduplicated", int((~has_id).sum()))  
        winners = pd.concat([winners, attempts[~has_id]], ignore_index=True)  
    return winners  