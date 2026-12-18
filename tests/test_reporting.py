"""Tests for the reporting dashboard. No network share or database required."""  
from __future__ import annotations

import importlib  
from datetime import date

import pandas as pd  
import pytest
import plotly.graph_objects as go
import argparse
from pathlib import Path
   

from reporting.__main__ import _copy_output, _window_days, parse_args
from reporting.metrics import (  
    build_dashboard_data, compute_kpis, daily_summary, failed_attempts_by_reason, make_period,  
)    
from reporting.render import render_dashboard  
from reporting.transform import (  
    KNOWN_EXCEPTION_TYPES,  
    STATUSES,  
    categorize_reason,  
    dedupe_invoices,  
    prepare_attempts,  
)
from reporting.charts import aht_chart, daily_volume_chart
from reporting.publish import LATEST_FILE_NAME, copy_to_destinations  
from reporting.settings import parse_path_list  

PERIOD = make_period(date(2026, 12, 15), 30)  # Nov 16 - Dec 15, 2026


def _row(invoice, status, start, *, exc_type=None, reason=None, seconds=10):  
    start_ts = pd.Timestamp(start)  
    return {  
        "File Name": "20261210_PAANS_BOT_v2.csv",  
        "Invoice Number": invoice,  
        "Group Number": 3,  
        "Status": f"ItemStatus.{status}",  
        "Exception Type": f"ExceptionType.{exc_type}" if exc_type else None,  
        "Exception Reason": reason,  
        "Start Time": start_ts,  
        "End Time": start_ts + pd.Timedelta(seconds=seconds),  
    }


def _attempts(*rows):  
    return prepare_attempts(pd.DataFrame(rows))


# ---------- dedupe: SUCCESS > FAILED > STAGED ----------

def test_success_replaces_earlier_failure():  
    df = _attempts(  
        _row("P1", "FAILED", "2026-12-01 08:00", exc_type="PYTHON", reason="TimeoutException: x"),  
        _row("P1", "SUCCESS", "2026-12-03 08:00"),  
    )  
    result = dedupe_invoices(df)  
    assert len(result) == 1  
    assert result.iloc[0]["Status"] == "SUCCESS"  
    assert result.iloc[0]["Transaction Date"] == pd.Timestamp("2026-12-03")


def test_failed_beats_later_staged():  
    df = _attempts(  
        _row("P1", "FAILED", "2026-12-01 08:00", exc_type="PYTHON"),  
        _row("P1", "STAGED", "2026-12-02 08:00"),  
    )  
    assert dedupe_invoices(df).iloc[0]["Status"] == "FAILED"


def test_most_recent_attempt_wins_within_same_status():  
    df = _attempts(  
        _row("P1", "FAILED", "2026-12-01 08:00", exc_type="PYTHON"),  
        _row("P1", "FAILED", "2026-12-05 08:00", exc_type="BUSINESS"),  
    )  
    assert dedupe_invoices(df).iloc[0]["Exception Type"] == "BUSINESS"


# ---------- metrics ----------

def test_success_rate_excludes_staged():  
    df = _attempts(  
        _row("P1", "SUCCESS", "2026-12-10 08:00"),  
        _row("P2", "SUCCESS", "2026-12-10 08:01"),  
        _row("P3", "SUCCESS", "2026-12-10 08:02"),  
        _row("P4", "FAILED", "2026-12-10 08:03", exc_type="PYTHON"),  
        _row("P5", "STAGED", "2026-12-10 08:04"),  
        _row("P6", "STAGED", "2026-12-10 08:05"),  
    )  
    kpis = compute_kpis(df, PERIOD)  
    assert kpis.volume == 6  
    assert kpis.staged == 2  
    assert kpis.success_rate == pytest.approx(75.0)  # 3 / (3 + 1)


def test_window_is_30_days_ending_on_end_date():  
    assert PERIOD.start == pd.Timestamp("2026-11-16")  
    assert PERIOD.end == pd.Timestamp("2026-12-15")  
    assert len(PERIOD.days) == 30


def test_daily_summary_includes_idle_days():  
    daily = daily_summary(_attempts(_row("P1", "SUCCESS", "2026-12-10 08:00")), PERIOD)  
    assert len(daily) == 30  
    assert daily.loc[pd.Timestamp("2026-12-10"), "success"] == 1  
    assert daily["success_rate"].isna().sum() == 29  # idle days are gaps, not 0%


def _trace_xs(fig: go.Figure) -> list[list]:  
    """x-values of each trace. Uses to_dict() because Plotly's type hints for  
    fig.data don't expose trace attributes like .x to Pylance."""  
    return [list(trace["x"]) for trace in fig.to_dict()["data"]]  


def test_charts_skip_idle_days():  
    df = _attempts(  
        _row("P1", "SUCCESS", "2026-12-10 08:00"),  
        _row("P2", "FAILED", "2026-12-12 08:00", exc_type="PYTHON"),  
    )  
    daily = daily_summary(df, PERIOD)  # 30 rows, 28 of them idle

    volume_xs = _trace_xs(daily_volume_chart(daily, target=95.0))  
    assert all(len(x) == 2 for x in volume_xs)     # bars + rate line  
    assert volume_xs[-1] == ["Dec 10", "Dec 12"]   # Dec 11 skipped

    assert len(_trace_xs(aht_chart(daily))[0]) == 2   


# ---------- PHI safety ----------

@pytest.mark.parametrize(("reason", "expected"), [  
    ("ElementClickInterceptedException: Message: element click intercepted ...",  
     "ElementClickInterceptedException"),  
    ("Invoice 117150784 not found: see details", "Invoice #### not found"),  
    (None, "Unspecified"),  
    ("", "Unspecified"),  
])  
def test_categorize_reason(reason, expected):  
    assert categorize_reason(reason) == expected


def test_categorize_reason_truncates_long_text():  
    assert len(categorize_reason("x" * 500)) <= 60


def test_rendered_dashboard_contains_no_invoice_numbers():  
    """End-to-end smoke test; also catches pandas/plotly API breakage."""  
    df = _attempts(  
        _row("P117150784", "SUCCESS", "2026-12-14 08:00"),  
        _row("P156044641", "FAILED", "2026-12-14 08:01", exc_type="PYTHON",  
             reason="ElementClickInterceptedException: Message: ..."),  
    )  
    html = render_dashboard(  
        build_dashboard_data(df, PERIOD, top_n=10),  
        title="Test Dashboard", target=95.0,  
        reports_used=["Transaction Report - 20261214.xlsx"], reports_skipped=[],  
    )  
    assert "Test Dashboard" in html  
    assert "P117150784" not in html  
    assert "P156044641" not in html
    assert "Items per active bot hour" not in html # throughput card removed


# ---------- all failed attempts (retries included) ----------

def test_failed_attempts_count_retries_and_recovery():  
    df = _attempts(  
        _row("P1", "FAILED", "2026-12-01 08:00", exc_type="PYTHON", reason="TimeoutException: x"),  
        _row("P1", "SUCCESS", "2026-12-02 08:00"),                      # P1 recovered  
        _row("P2", "FAILED", "2026-12-03 08:00", exc_type="PYTHON", reason="TimeoutException: x"),  
        _row("P3", "FAILED", "2026-12-04 08:00", exc_type="PYTHON", reason="NoSuchElementException: y"),  
        _row("P3", "FAILED", "2026-12-05 08:00", exc_type="PYTHON", reason="NoSuchElementException: y"),  
    )  
    table = failed_attempts_by_reason(df, PERIOD)

    assert table.loc["TimeoutException"].tolist() == [2, 1, 1]        # attempts, recovered, unresolved  
    assert table.loc["NoSuchElementException"].tolist() == [2, 0, 2]  # retried, never recovered

    data = build_dashboard_data(df, PERIOD, top_n=10)  
    assert (data.failed_attempt_total, data.failed_attempt_recovered) == (4, 1)  


# ---------- drift guard: dashboard vs bot enums ----------

def _find_enum(name):  
    for module_name in ("db.models", "db.exceptions"):  
        try:  
            module = importlib.import_module(module_name)  
        except ImportError:  
            continue  
        if hasattr(module, name):  
            return getattr(module, name)  
    return None


@pytest.mark.parametrize(("enum_name", "expected"), [  
    ("ItemStatus", set(STATUSES)),  
    ("ExceptionType", set(KNOWN_EXCEPTION_TYPES)),  
])  
def test_dashboard_matches_bot_enums(enum_name, expected):  
    enum_cls = _find_enum(enum_name)  
    if enum_cls is None:  
        pytest.skip(f"{enum_name} not found in db.models/db.exceptions; update _find_enum()")  
    assert {m.name.upper() for m in enum_cls} == expected, (  
        f"{enum_name} changed in the bot. Update reporting/transform.py to match."  
    )  


    # ---------- --window-days option ----------

@pytest.mark.parametrize(("value", "expected"), [("1", 1), ("30", 30), ("90", 90), ("365", 365)])  
def test_window_days_accepts_valid_values(value, expected):  
    assert _window_days(value) == expected


@pytest.mark.parametrize("value", ["0", "366", "-5", "abc", "30.5", ""])  
def test_window_days_rejects_invalid_values(value):  
    with pytest.raises(argparse.ArgumentTypeError):  
        _window_days(value)


def test_invalid_window_exits_with_code_2():  
    """run-dashboard-local.bat relies on exit code 2 to ask again."""  
    with pytest.raises(SystemExit) as exc:  
        parse_args(["--window-days", "400"])  
    assert exc.value.code == 2


def test_90_day_window_compares_against_prior_90_days():  
    period = make_period(date(2026, 12, 17), 90)  
    assert period.start == pd.Timestamp("2026-09-19")  
    assert len(period.previous().days) == 90  
    assert period.previous().end == period.start - pd.Timedelta(days=1)  


    # ---------- --copy / DASHBOARD_COPY_DIR ----------

def test_parse_path_list():  
    assert parse_path_list(None) == ()  
    assert parse_path_list("   ") == ()  
    assert parse_path_list(r"C:\Team Site - Documents\Dash") == (Path(r"C:\Team Site - Documents\Dash"),)  
    assert parse_path_list(r"C:\One; \\server\share\Two ;") == (Path(r"C:\One"), Path(r"\\server\share\Two"))


def test_copy_overwrites_latest_file(tmp_path):  
    source = tmp_path / "Printing_Itemized_Statement_Dashboard_20261217_90d.html"  
    source.write_text("new month", encoding="utf-8")  
    dest = tmp_path / "onedrive"  
    dest.mkdir()  
    (dest / LATEST_FILE_NAME).write_text("last month", encoding="utf-8")

    assert copy_to_destinations(source, [dest]) == []  
    assert (dest / LATEST_FILE_NAME).read_text(encoding="utf-8") == "new month"  
    assert not (dest / f"{LATEST_FILE_NAME}.tmp").exists()


def test_copy_missing_folder_fails_but_others_still_copy(tmp_path):  
    source = tmp_path / "dashboard.html"  
    source.write_text("x", encoding="utf-8")  
    good, missing = tmp_path / "good", tmp_path / "missing"  
    good.mkdir()

    assert copy_to_destinations(source, [missing, good]) == [missing]  
    assert (good / LATEST_FILE_NAME).exists()  
    assert not missing.exists()  # never created


def test_copy_output_exit_codes(tmp_path):  
    source = tmp_path / "dashboard.html"  
    source.write_text("x", encoding="utf-8")  
    assert _copy_output(source, ()) == 0                       # not configured: skip, still success  
    assert _copy_output(source, (tmp_path,)) == 0              # copied  
    assert _copy_output(source, (tmp_path / "nope",)) == 1     # failed: .bat retry loop should notice


def test_copy_flag_is_opt_in():  
    assert parse_args([]).copy is False  
    assert parse_args(["--copy"]).copy is True  