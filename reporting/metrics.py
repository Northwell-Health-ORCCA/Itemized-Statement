"""Turn cleaned attempts into the numbers shown on the dashboard."""  
from __future__ import annotations

from dataclasses import dataclass  
from datetime import date

import pandas as pd

from .transform import COMPLETED_STATUSES, KNOWN_EXCEPTION_TYPES, STATUSES, dedupe_invoices


@dataclass(frozen=True)  
class Period:  
    """An inclusive range of whole days."""  
    start: pd.Timestamp  
    end: pd.Timestamp

    @property  
    def end_exclusive(self) -> pd.Timestamp:  
        return self.end + pd.Timedelta(days=1)

    @property  
    def days(self) -> pd.DatetimeIndex:  
        return pd.date_range(self.start, self.end, freq="D")

    @property  
    def label(self) -> str:  
        return f"{self.start:%b %d, %Y} – {self.end:%b %d, %Y}"

    def previous(self) -> "Period":  
        """The same-length window immediately before this one."""  
        length = len(self.days)  
        prev_end = self.start - pd.Timedelta(days=1)  
        return Period(prev_end - pd.Timedelta(days=length - 1), prev_end)


def make_period(end_date: date, window_days: int) -> Period:  
    end = pd.Timestamp(end_date).normalize()  
    return Period(end - pd.Timedelta(days=window_days - 1), end)


@dataclass(frozen=True)  
class Kpis:  
    volume: int                 # unique invoices (after dedupe)  
    attempts: int               # raw bot attempts in the window  
    success: int  
    failed: int  
    staged: int  
    success_rate: float | None  # percent  
    failure_rate: float | None  # percent  
    aht_seconds: float | None


@dataclass(frozen=True)  
class DashboardData:  
    period: Period  
    current: Kpis  
    prior: Kpis  
    daily: pd.DataFrame  
    failures_by_type: pd.Series  
    top_failure_reasons: pd.Series  
    failed_attempt_reasons: pd.DataFrame   # top N reasons, every failed attempt  
    failed_attempt_total: int  
    failed_attempt_recovered: int


# ---------- helpers ----------

def _in_period(df: pd.DataFrame, period: Period) -> pd.DataFrame:  
    return df[(df["Start Time"] >= period.start) & (df["Start Time"] < period.end_exclusive)]


def outcomes_for_period(attempts: pd.DataFrame, period: Period) -> pd.DataFrame:  
    """Final invoice outcomes in the window.

    Only history up to the window's end is deduped, so rerunning a past window  
    (e.g. --end-date 2026-11-30) always gives the same numbers.  
    """  
    history = attempts[attempts["Start Time"] < period.end_exclusive]  
    return _in_period(dedupe_invoices(history), period)


def work_for_period(attempts: pd.DataFrame, period: Period) -> pd.DataFrame:  
    """Every completed bot attempt in the window, retries included. Used for AHT."""  
    work = _in_period(attempts, period)  
    return work[work["Status"].isin(COMPLETED_STATUSES)]


def _ratio(num: float, den: float, scale: float = 1.0) -> float | None:  
    return float(num) / float(den) * scale if den else None


def _mean(series: pd.Series) -> float | None:  
    value = series.mean()  
    return None if pd.isna(value) else float(value)


# ---------- public calculations ----------

def compute_kpis(attempts: pd.DataFrame, period: Period) -> Kpis:  
    outcomes = outcomes_for_period(attempts, period)  
    work = work_for_period(attempts, period)

    counts = outcomes["Status"].value_counts()  
    success, failed, staged = (int(counts.get(s, 0)) for s in STATUSES)  
    completed = success + failed

    return Kpis(  
        volume=len(outcomes),  
        attempts=len(_in_period(attempts, period)),  
        success=success,  
        failed=failed,  
        staged=staged,  
        success_rate=_ratio(success, completed, 100),  
        failure_rate=_ratio(failed, completed, 100),  
        aht_seconds=_mean(work["Handling Seconds"]),  
    )


def daily_summary(attempts: pd.DataFrame, period: Period) -> pd.DataFrame:  
    """One row per calendar day in the window, including zero-volume days."""  
    outcomes = outcomes_for_period(attempts, period)

    if outcomes.empty:  
        counts = pd.DataFrame(0, index=period.days, columns=list(STATUSES))  
    else:  
        counts = (  
            outcomes.groupby(["Transaction Date", "Status"]).size()  
            .unstack(fill_value=0)  
            .reindex(index=period.days, columns=list(STATUSES), fill_value=0)  
        )

    daily = counts.rename(columns=str.lower)  
    daily.index.name = "date"  
    completed = daily["success"] + daily["failed"]  
    daily["volume"] = completed + daily["staged"]  
    daily["success_rate"] = daily["success"] / completed.where(completed > 0) * 100  # NaN on idle days

    work = work_for_period(attempts, period)  
    daily["aht_seconds"] = work.groupby("Transaction Date")["Handling Seconds"].mean().reindex(period.days)

    return daily


def failure_breakdowns(attempts: pd.DataFrame, period: Period, top_n: int) -> tuple[pd.Series, pd.Series]:  
    """Final (deduped) failures by exception type and by top reason."""  
    outcomes = outcomes_for_period(attempts, period)  
    failed = outcomes[outcomes["Status"] == "FAILED"]

    by_type = failed["Exception Type"].fillna("UNSPECIFIED").value_counts()  
    order = list(KNOWN_EXCEPTION_TYPES) + [t for t in by_type.index if t not in KNOWN_EXCEPTION_TYPES]  
    by_type = by_type.reindex(order, fill_value=0)

    top_reasons = failed["Failure Reason"].fillna("Unspecified").value_counts().head(top_n)  
    return by_type, top_reasons


def failed_attempts_by_reason(attempts: pd.DataFrame, period: Period) -> pd.DataFrame:  
    """Every FAILED attempt in the window (retries included), grouped by reason.

    Columns: attempts, recovered (invoice later succeeded), unresolved.  
    Sorted by attempts, most first. Unlike failure_breakdowns, nothing is deduped.  
    """  
    columns = ["attempts", "recovered", "unresolved"]  
    window = _in_period(attempts, period)  
    failed = window[window["Status"] == "FAILED"]  
    if failed.empty:  
        return pd.DataFrame(columns=columns, dtype="int64")

    # An attempt counts as recovered if its invoice succeeded at any point up to the window's end.  
    history = attempts[attempts["Start Time"] < period.end_exclusive]  
    succeeded = set(history.loc[history["Status"] == "SUCCESS", "Invoice Number"].dropna())

    table = (  
        failed.assign(recovered=failed["Invoice Number"].isin(succeeded))  
        .groupby(failed["Failure Reason"].fillna("Unspecified"))["recovered"]  
        .agg(attempts="size", recovered="sum")  
    )  
    table["unresolved"] = table["attempts"] - table["recovered"]  
    return table[columns].sort_values("attempts", ascending=False)


def build_dashboard_data(attempts: pd.DataFrame, period: Period, top_n: int) -> DashboardData:  
    by_type, top_reasons = failure_breakdowns(attempts, period, top_n)  
    attempt_table = failed_attempts_by_reason(attempts, period)  # full table, so totals cover every reason

    return DashboardData(  
        period=period,  
        current=compute_kpis(attempts, period),  
        prior=compute_kpis(attempts, period.previous()),  
        daily=daily_summary(attempts, period),  
        failures_by_type=by_type,  
        top_failure_reasons=top_reasons,  
        failed_attempt_reasons=attempt_table.head(top_n),  
        failed_attempt_total=int(attempt_table["attempts"].sum()),  
        failed_attempt_recovered=int(attempt_table["recovered"].sum()),  
    )  