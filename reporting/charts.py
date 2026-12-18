"""Plotly figures styled to the Northwell report design guide."""  
from __future__ import annotations

import pandas as pd  
import plotly.graph_objects as go  
from plotly.subplots import make_subplots

# Northwell report design guide palette (no purple, per the guide)  
NAVY, DARK, ACCENT = "#003865", "#002744", "#0077C8"  
GREEN, RED, ORANGE = "#00843D", "#C8102E", "#ED8B00"  
GRAY_200, GRAY_300, GRAY_400, GRAY_600, GRAY_800 = "#EFEFEF", "#D9D9D9", "#ADADAD", "#6B6B6B", "#333333"  
FONT = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"

EXCEPTION_COLORS = {"BUSINESS": ORANGE, "APPLICATION": ACCENT, "PYTHON": NAVY}  
PLOT_CONFIG = {  
    "displaylogo": False,  
    "responsive": True,  
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],  
}


def to_div(fig: go.Figure) -> str:  
    """HTML snippet for one chart. Plotly.js itself is embedded once in the template."""  
    return fig.to_html(full_html=False, include_plotlyjs=False, config=PLOT_CONFIG)


def _style(fig: go.Figure, *, height: int = 380, hovermode: str = "x unified") -> go.Figure:  
    fig.update_layout(  
        height=height,  
        font=dict(family=FONT, size=12, color=GRAY_800),  
        paper_bgcolor="white",  
        plot_bgcolor="white",  
        margin=dict(l=60, r=60, t=40, b=50),  
        hovermode=hovermode,  
        legend=dict(orientation="h", x=0, y=1.12),  
        bargap=0.25,  
    )  
    fig.update_xaxes(showgrid=False, linecolor=GRAY_300, tickfont=dict(color=GRAY_600))  
    fig.update_yaxes(gridcolor=GRAY_200, zeroline=False, tickfont=dict(color=GRAY_600),  
                     title_font=dict(color=GRAY_600, size=11))  
    return fig


def _empty(message: str, height: int = 320) -> go.Figure:  
    fig = go.Figure()  
    fig.add_annotation(text=message, x=0.5, y=0.5, xref="paper", yref="paper",  
                       showarrow=False, font=dict(size=14, color=GRAY_600))  
    fig.update_xaxes(visible=False)  
    fig.update_yaxes(visible=False)  
    return _style(fig, height=height)


def _day_labels(index: pd.Index) -> list[str]:  
    """Category labels for the x-axis. A category axis shows only the days we pass in,  
    so idle days don't leave gaps the way a date axis would."""  
    # Filtering a DataFrame types its index as a plain Index; wrapping it in  
    # DatetimeIndex tells Pylance (and guarantees at runtime) that it holds dates.  
    return [f"{d:%b %d}" for d in pd.DatetimeIndex(index)]


def daily_volume_chart(daily: pd.DataFrame, target: float) -> go.Figure:  
    # Skip days with no files or no rows, so bars and the rate line run continuously.  
    active = daily[daily["volume"] > 0]  
    if active.empty:  
        return _empty("No transactions in this period", height=420)

    x = _day_labels(active.index)  
    fig = make_subplots(specs=[[{"secondary_y": True}]])

    for col, name, color in (("success", "Success", GREEN), ("failed", "Failed", RED), ("staged", "Staged", ORANGE)):  
        fig.add_trace(  
            go.Bar(x=x, y=active[col], name=name, marker_color=color, hovertemplate="%{y:,}"),  
            secondary_y=False,  
        )

    # connectgaps also bridges days that had only STAGED items (no success rate).  
    fig.add_trace(  
        go.Scatter(x=x, y=active["success_rate"], name="Success Rate",  
                   mode="lines+markers", line=dict(color=NAVY, width=2.5), marker=dict(size=6),  
                   connectgaps=True, hovertemplate="%{y:.1f}%"),  
        secondary_y=True,  
    )

    # 95% target line, drawn against the right-hand (percent) axis  
    fig.add_shape(type="line", xref="paper", x0=0, x1=1, yref="y2", y0=target, y1=target,  
                  line=dict(color=GRAY_600, width=1.5, dash="dash"))  
    fig.add_annotation(xref="paper", x=1, yref="y2", y=target, text=f"Target {target:.0f}%",  
                       showarrow=False, xanchor="right", yanchor="bottom",  
                       font=dict(size=11, color=GRAY_600))

    fig.update_layout(barmode="stack")  
    fig.update_xaxes(type="category")  
    fig.update_yaxes(title_text="Invoices", rangemode="tozero", secondary_y=False)  
    fig.update_yaxes(title_text="Success Rate", range=[0, 105], ticksuffix="%",  
                     showgrid=False, secondary_y=True)  
    return _style(fig, height=420)


def exception_type_chart(by_type: pd.Series) -> go.Figure:  
    if by_type.sum() == 0:  
        return _empty("No failures in this period")

    fig = go.Figure(go.Bar(  
        x=by_type.index, y=by_type.values,  
        marker_color=[EXCEPTION_COLORS.get(t, GRAY_400) for t in by_type.index],  
        text=by_type.values, textposition="outside", cliponaxis=False,  
        hovertemplate="%{x}: %{y:,} failed invoice(s)<extra></extra>",  
    ))  
    fig.update_yaxes(title_text="Failed Invoices", rangemode="tozero")  
    fig.update_layout(showlegend=False)  
    return _style(fig, height=340, hovermode="closest")


def top_reasons_chart(top_reasons: pd.Series) -> go.Figure:  
    if top_reasons.empty:  
        return _empty("No failures in this period")

    ordered = top_reasons.sort_values()  # ascending, so the largest bar ends up on top  
    fig = go.Figure(go.Bar(  
        x=ordered.values, y=ordered.index, orientation="h", marker_color=RED,  
        text=ordered.values, textposition="outside", cliponaxis=False,  
        hovertemplate="%{y}: %{x:,}<extra></extra>",  
    ))  
    fig.update_xaxes(title_text="Failed Invoices", rangemode="tozero", showgrid=True, gridcolor=GRAY_200)  
    fig.update_yaxes(automargin=True, showgrid=False)  
    fig.update_layout(showlegend=False)  
    return _style(fig, height=max(340, 36 * len(ordered) + 100), hovermode="closest")


def aht_chart(daily: pd.DataFrame) -> go.Figure:  
    # Skip days with no completed attempts so the line runs continuously.  
    active = daily.dropna(subset=["aht_seconds"])  
    if active.empty:  
        return _empty("No completed attempts in this period")

    fig = go.Figure(go.Scatter(  
        x=_day_labels(active.index), y=active["aht_seconds"], name="Avg Handling Time",  
        mode="lines+markers", line=dict(color=ACCENT, width=2.5), marker=dict(size=6),  
        hovertemplate="%{y:.1f} sec<extra></extra>",  
    ))  
    fig.update_xaxes(type="category")  
    fig.update_yaxes(title_text="Seconds per Item", rangemode="tozero")  
    fig.update_layout(showlegend=False)  
    return _style(fig, height=360)


def failed_attempts_chart(table: pd.DataFrame) -> go.Figure:  
    if table.empty:  
        return _empty("No failed attempts in this period")

    ordered = table.sort_values("attempts")  # ascending, so the largest bar ends up on top  
    labels = [str(reason) for reason in ordered.index]

    fig = go.Figure()  
    for col, name, color in (("unresolved", "Not recovered", RED),  
                             ("recovered", "Recovered on retry", ORANGE)):  
        fig.add_trace(go.Bar(  
            x=ordered[col], y=labels, name=name, orientation="h", marker_color=color,  
            hovertemplate="%{y}: %{x:,}<extra>" + name + "</extra>",  
        ))

    fig.update_layout(barmode="stack")  
    fig.update_xaxes(title_text="Failed Attempts", rangemode="tozero", showgrid=True, gridcolor=GRAY_200)  
    fig.update_yaxes(automargin=True, showgrid=False)  
    return _style(fig, height=max(340, 36 * len(ordered) + 120), hovermode="closest")  