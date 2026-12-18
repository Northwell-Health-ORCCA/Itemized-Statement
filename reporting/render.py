"""Format the numbers and render the single-file HTML dashboard."""  
from __future__ import annotations

from datetime import datetime  
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape  
from plotly.offline import get_plotlyjs

from . import charts  
from .metrics import DashboardData, Kpis

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"


# ---------- formatting ----------

def _fmt_pct(v: float | None) -> str:  
    return "—" if v is None else f"{v:.1f}%"


def _fmt_secs(v: float | None) -> str:  
    if v is None:  
        return "—"  
    if v < 60:  
        return f"{v:.1f} sec"  
    minutes, seconds = divmod(round(v), 60)  
    return f"{minutes}m {seconds:02d}s"


def _delta(cur: float | None, prev: float | None, *, mode: str, better: str | None,  
           window_days: int) -> tuple[str, str]:  
    """Return (text, css class) comparing current vs prior period.

    mode:   'pts' (percentage points), 'pct' (percent change), 'sec', 'num'  
    better: 'higher', 'lower', or None (neutral, no good/bad coloring)  
    """  
    suffix = f"vs prior {window_days} days"  
    if cur is None or prev is None or (mode == "pct" and prev == 0):  
        return "No prior-period data", "delta-neutral"

    diff = cur - prev  
    if abs(diff) < 0.05:  
        return f"No change {suffix}", "delta-neutral"

    text = {  
        "pts": f"{diff:+.1f} pts",  
        "pct": f"{diff / prev * 100:+.1f}%" if prev else "",  
        "sec": f"{diff:+.1f} sec",  
        "num": f"{diff:+,.0f}",  
    }[mode]

    if better is None:  
        css = "delta-neutral"  
    else:  
        improved = (diff > 0) == (better == "higher")  
        css = "delta-good" if improved else "delta-bad"  
    return f"{text} {suffix}", css


def _card(label: str, value: str, detail: str, delta: tuple[str, str], accent: str) -> dict:  
    text, css = delta  
    return {"label": label, "value": value, "detail": detail,  
            "delta_text": text, "delta_class": css, "accent": accent}


def _build_cards(cur: Kpis, prev: Kpis, target: float, window_days: int) -> list[dict]:  
    d = lambda c, p, **kw: _delta(c, p, window_days=window_days, **kw)  # noqa: E731  
    meets_target = cur.success_rate is not None and cur.success_rate >= target

    return [  
        _card("Total Volume", f"{cur.volume:,}",  
              f"Unique invoices · {cur.attempts:,} bot attempts",  
              d(cur.volume, prev.volume, mode="pct", better=None), "navy"),  
        _card("Success Rate", _fmt_pct(cur.success_rate),  
              f"{cur.success:,} succeeded · target {target:.0f}%",  
              d(cur.success_rate, prev.success_rate, mode="pts", better="higher"),  
              "green" if meets_target else "red"),  
        _card("Failure Rate", _fmt_pct(cur.failure_rate), f"{cur.failed:,} failed",  
              d(cur.failure_rate, prev.failure_rate, mode="pts", better="lower"), "red"),  
        _card("Staged", f"{cur.staged:,}", "Awaiting processing",  
              d(cur.staged, prev.staged, mode="num", better=None), "orange"),  
        _card("Avg Handling Time", _fmt_secs(cur.aht_seconds), "Per completed bot attempt",  
              d(cur.aht_seconds, prev.aht_seconds, mode="sec", better="lower"), "accent"),  
    ]


def _build_alert(cur: Kpis, target: float) -> dict:  
    if cur.success_rate is None:  
        return {"kind": "info", "title": "No completed transactions",  
                "body": "No SUCCESS or FAILED invoices were recorded in this period."}  
    if cur.success_rate >= target:  
        return {"kind": "ok", "title": "Meeting target",  
                "body": f"Success rate of {cur.success_rate:.1f}% meets the {target:.0f}% target."}  
    gap = target - cur.success_rate  
    return {"kind": "crit", "title": "Below target",  
            "body": (f"Success rate of {cur.success_rate:.1f}% is {gap:.1f} pts below the "  
                     f"{target:.0f}% target ({cur.failed:,} failed invoices).")}


# ---------- main entry ----------

def render_dashboard(data: DashboardData, *, title: str, target: float,  
                     reports_used: list[str], reports_skipped: list[str]) -> str:  
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR),  
                      autoescape=select_autoescape(["html", "html.j2"]))  
    template = env.get_template("dashboard.html.j2")  
    window_days = len(data.period.days)

    return template.render(  
        title=title,  
        period_label=data.period.label,  
        prior_label=data.period.previous().label,  
        generated_at=datetime.now().strftime("%b %d, %Y %I:%M %p"),  
        window_days=window_days,  
        target=target,  
        cards=_build_cards(data.current, data.prior, target, window_days),  
        alert=_build_alert(data.current, target),  
        chart_daily=charts.to_div(charts.daily_volume_chart(data.daily, target)),  
        chart_types=charts.to_div(charts.exception_type_chart(data.failures_by_type)),  
        chart_reasons=charts.to_div(charts.top_reasons_chart(data.top_failure_reasons)),  
        chart_failed_attempts=charts.to_div(charts.failed_attempts_chart(data.failed_attempt_reasons)),  
        failed_attempt_total=data.failed_attempt_total,  
        failed_attempt_recovered=data.failed_attempt_recovered,  
        failed_attempt_recovered_pct=_fmt_pct(  
            data.failed_attempt_recovered / data.failed_attempt_total * 100  
            if data.failed_attempt_total else None  
        ),  
        chart_aht=charts.to_div(charts.aht_chart(data.daily)),  
        reports_used_count=len(reports_used),  
        reports_skipped=reports_skipped,  
        plotly_js=get_plotlyjs(),  # embedded inline so the file works offline  
    )  