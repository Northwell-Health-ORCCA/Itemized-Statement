from __future__ import annotations

import html  
import os  
from dataclasses import dataclass, field  
from datetime import datetime  
from pathlib import Path
import argparse
from dotenv import load_dotenv
import pandas as pd  
import win32com.client as win32
from loguru import logger



@dataclass  
class SummaryConfig:  
    """All settings for the workflow. Override any field when constructing."""

    # --- input file ---  
    load_dotenv()
    main_dir: Path = field(  
        default_factory=lambda: Path(os.environ["OUTPUT_FILE_PATH"])  
    )  
    report_date: datetime = field(default_factory=datetime.today)   # evaluated per instance  
    sheet_name: int | str = 0  
    header_row: int = 0

    # --- column names ---  
    status_col: str = "Status"  
    group_col: str = "Group"                    # currently unused  
    date_col: str = "Start Time"  
    file_name_col: str = "File Name"  
    exception_reason_col: str = "Exception Reason"  
    exception_type_col: str = "Exception Type"  
    invoice_col: str = "Invoice Number"

    # --- classification ---  
    success_values: frozenset = frozenset({"success"})  
    fail_values: frozenset = frozenset({"failed"})  
    outcomes: tuple = ("Success", "Fail", "Other")

    alert_threshold: float = 0.97  
    lookback_days: int | None = None            # None = all rows, 0 = today only

    # --- exceptions table ---  
    business_exception: str = "business exception"  
    application_exception: tuple = ("python", "application")   # not used yet  
    max_exception_rows: int = 50  
    show_reason: bool = False

    # --- output ---  
    title: str = "Printing Itemized Statement Summary"  
    dry_run: bool = True  
    preview_path: Path = Path("./logs/preview.html")

    # --- email ---  
    email_from: str | None = field(default_factory=lambda: os.environ["EMAIL_FROM"])  
    email_to: str | None = field(  
        default_factory=lambda: os.environ.get("EMAIL_TO", os.environ["EMAIL_FROM"])  
    )

    # --- styling ---  
    navy: str = "#1f3a5f"  
    green: str = "#1e8449"  
    red: str = "#c0392b"  
    amber: str = "#b9770e"  
    gray: str = "#666666"  
    red_bg: str = "#fdecea"  
    font: str = "font-family:Arial,Helvetica,sans-serif;"

    # --- derived values ---  
    @property  
    def xlsx_path(self) -> Path:  
        return self.main_dir / f"Transaction Report - {self.report_date:%Y%m%d}.xlsx"

    @property  
    def required_cols(self) -> list[str]:  
        return [  
            self.status_col, self.date_col, self.exception_type_col,  
            self.exception_reason_col, self.invoice_col,  
        ]


class Summary:  
    """Load the transaction report, summarize it, and email the result."""

    def __init__(self, config: SummaryConfig | None = None):  
        self.cfg = config or SummaryConfig()

    # ---------- 1. Load ----------  
    def load_data(self) -> pd.DataFrame:  
        """Read the Excel file and return a cleaned, filtered DataFrame."""  
        cfg = self.cfg  
        path = cfg.xlsx_path  
        if not path.exists():  
            raise FileNotFoundError(f"Excel file not found: {path}")

        df = pd.read_excel(path, sheet_name=cfg.sheet_name,  
                           header=cfg.header_row, engine="openpyxl")

        # Excel headers often have stray spaces; normalize them  
        df.columns = df.columns.astype(str).str.strip()

        # Check columns BEFORE touching them  
        missing = [c for c in cfg.required_cols if c not in df.columns]  
        if missing:  
            raise ValueError(f"Missing expected column(s): {missing}. Found: {list(df.columns)}")

        # Dates: convert, and flag anything unparseable instead of hiding it  
        df[cfg.date_col] = pd.to_datetime(df[cfg.date_col], errors="coerce")  
        bad_dates = int(df[cfg.date_col].isna().sum())  
        if bad_dates:  
            logger.warning(f"Warning: dropping {bad_dates} row(s) with a missing or invalid {cfg.date_col}.")  
            df = df.dropna(subset=[cfg.date_col])

        # Lookback filter (no-op while lookback_days is None)  
        if cfg.lookback_days is not None:  
            cutoff = pd.Timestamp.now().normalize() - pd.Timedelta(days=cfg.lookback_days)  
            df = df[df[cfg.date_col] >= cutoff]

        df = df.copy()

        # Strip enum prefixes (regex=False so "." is literal)  
        df[cfg.status_col] = (  
            df[cfg.status_col].fillna("").astype(str).str.replace("ItemStatus.", "", regex=False)  
        )  
        df[cfg.exception_type_col] = (  
            df[cfg.exception_type_col].fillna("").astype(str)  
            .str.replace("ExceptionType.", "", regex=False)  
        )  
        df[cfg.exception_reason_col] = df[cfg.exception_reason_col].fillna("")

        inv = df[cfg.invoice_col].fillna("").astype(str).str.strip()  
        df[cfg.invoice_col] = inv.replace("", "(missing)")

        return df

    # ---------- 2. Aggregate ----------  
    def classify(self, value) -> str:  
        v = str(value).strip().lower()  
        if v in self.cfg.success_values:  
            return "Success"  
        if v in self.cfg.fail_values:  
            return "Fail"  
        return "Other"

    def summarize(self, df: pd.DataFrame) -> dict:  
        """Return overall counts, total, and success rate."""  
        outcome = df[self.cfg.status_col].map(self.classify)

        counts = outcome.value_counts().reindex(list(self.cfg.outcomes), fill_value=0)  
        logger.info(f"Counts:\n{counts}")  
        total = int(counts.sum())  
        rate = counts["Success"] / total          # safe: run() guards against empty df

        return {"counts": counts, "total": total, "rate": rate}

    def build_exceptions(self, df: pd.DataFrame) -> pd.DataFrame:  
        """Rows for the Exceptions table; non-business exceptions sort first."""  
        cfg = self.cfg  
        outcome = df[cfg.status_col].map(self.classify)  
        has_type = df[cfg.exception_type_col].astype(str).str.strip() != ""  
        mask = (outcome == "Fail") | has_type     # failed rows, or any row with an exception type

        ex = df.loc[mask, [cfg.invoice_col, cfg.exception_type_col,  
                           cfg.exception_reason_col]].copy()  
        ex.columns = ["Invoice Number", "Type", "Reason"]  
        ex["Type"] = ex["Type"].astype(str).str.strip().replace("", "Unknown")  
        ex["Reason"] = ex["Reason"].astype(str).str.strip()  
        ex["Is Business"] = ex["Type"].str.lower().str.contains(  
            cfg.business_exception, regex=False  
        )

        # False sorts before True, so items needing investigation come first  
        return ex.sort_values(["Is Business", "Invoice Number"]).reset_index(drop=True)

    # ---------- 3. Format ----------  
    def _th(self, text: str, align: str = "left") -> str:  
        navy, font = self.cfg.navy, self.cfg.font  
        return (  
            f"<th align='{align}' bgcolor='{navy}' style='{font}background:{navy};color:#ffffff;"  
            f"padding:8px 12px;font-size:13px;text-align:{align};border:1px solid {navy};'>"  
            f"{html.escape(text)}</th>"  
        )

    def _td(self, text, align: str = "left", style: str = "", bg: str = "#ffffff") -> str:  
        font = self.cfg.font  
        return (  
            f"<td align='{align}' bgcolor='{bg}' style='{font}padding:8px 12px;font-size:13px;"  
            f"border:1px solid #d9d9d9;text-align:{align};background:{bg};{style}'>"  
            f"{html.escape(str(text))}</td>"  
        )

    def format_plain(self, overall: dict, exceptions: pd.DataFrame, title: str) -> str:  
        cfg = self.cfg  
        lines = [  
            cfg.title,  
            title,  
            "",  
            f"Total: {overall['total']}",  
            f"Success: {overall['counts']['Success']} ({overall['rate']:.1%})",  
            f"Fail: {overall['counts']['Fail']}",  
            f"Other: {overall['counts']['Other']}",  
            "",  
            "EXCEPTIONS",  
            "Business Team to manually print the exceptions listed below.",  
            "If the Exception Type is listed as anything other than a Business Exception",  
            "it will be investigated further by the ORCCA Team.",  
            "",  
        ]  
        if exceptions.empty:  
            lines.append("No exceptions for this run.")  
        else:  
            cols = ["Invoice Number", "Type"] + (["Reason"] if cfg.show_reason else [])  
            lines.append(exceptions[cols].head(cfg.max_exception_rows).to_string(index=False))  
            extra = len(exceptions) - cfg.max_exception_rows  
            if extra > 0:  
                lines.append(f"...and {extra} more not shown.")  
        return "\n".join(lines)

    def format_html(self, overall: dict, exceptions: pd.DataFrame, title: str) -> str:  
        cfg = self.cfg  
        navy, green, red, amber, gray = cfg.navy, cfg.green, cfg.red, cfg.amber, cfg.gray  
        font = cfg.font  
        c = overall["counts"]  
        rate_color = green if overall["rate"] >= cfg.alert_threshold else red

        # --- Summary line (total + success rate) ---  
        headline = (  
            f"<p style='{font}font-size:14px;color:#333333;margin:0 0 16px 0;'>"  
            f"<b>{overall['total']}</b> total  |  "  
            f"Success rate: <b style='color:{rate_color}'>{overall['rate']:.1%}</b></p>"  
        )

        # --- Outcome table ---  
        outcome_rows = [  
            ("Success", int(c["Success"]), f"color:{green};font-weight:bold;"),  
            ("Fail",    int(c["Fail"]),    f"color:{red};font-weight:bold;" if c["Fail"] else ""),  
            ("Other",   int(c["Other"]),   f"color:{amber};font-weight:bold;" if c["Other"] else ""),  
        ]  
        outcome_html = (  
            "<table width='100%' cellpadding='0' cellspacing='0' border='0' "  
            "style='border-collapse:collapse;'>"  
            f"<tr>{self._th('Outcome')}{self._th('Count', 'right')}</tr>"  
            + "".join(  
                f"<tr>{self._td(n)}{self._td(v, 'right', s)}</tr>" for n, v, s in outcome_rows  
            )  
            + "</table>"  
        )  
        note = (  
            f"<p style='{font}font-size:12px;color:{gray};margin:8px 0 0 0;'>"  
            f"Success rate is shown in red when below the {cfg.alert_threshold:.0%} threshold.</p>"  
        )

        # --- Exceptions table ---  
        if exceptions.empty:  
            exceptions_html = (  
                f"<p style='{font}font-size:13px;color:{green};'>No exceptions for this run.</p>"  
            )  
        else:  
            shown = exceptions.head(cfg.max_exception_rows)  
            header = (  
                self._th("Invoice Number") + self._th("Type")  
                + (self._th("Reason") if cfg.show_reason else "")  
            )  
            rows = ""  
            for _, r in shown.iterrows():  
                flagged = not r["Is Business"]            # needs investigation  
                bg = cfg.red_bg if flagged else "#ffffff"  
                type_style = f"color:{red};font-weight:bold;" if flagged else ""  
                rows += (  
                    f"<tr>{self._td(r['Invoice Number'], bg=bg)}"  
                    f"{self._td(r['Type'], style=type_style, bg=bg)}"  
                    + (self._td(r["Reason"], bg=bg) if cfg.show_reason else "")  
                    + "</tr>"  
                )  
            extra = len(exceptions) - len(shown)  
            more = (  
                f"<p style='{font}font-size:12px;color:{gray};'>...and {extra} more not shown.</p>"  
                if extra > 0 else ""  
            )  
            exceptions_html = (  
                "<table width='100%' cellpadding='0' cellspacing='0' border='0' "  
                f"style='border-collapse:collapse;'><tr>{header}</tr>{rows}</table>{more}"  
            )

        return f"""  
<html>  
<body style="margin:0;padding:0;background:#f2f4f7;">  
<table width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#f2f4f7">  
 <tr><td align="center" style="padding:20px 10px;">  
  <table width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff"  
         style="border:1px solid #d9d9d9;">  
   <tr><td bgcolor="{navy}" style="padding:20px 24px;background:{navy};">  
     <div style="{font}font-size:20px;font-weight:bold;color:#ffffff;">{html.escape(cfg.title)}</div>  
     <div style="{font}font-size:12px;color:#c9d3e0;padding-top:4px;">{html.escape(title)}</div>  
   </td></tr>  
   <tr><td style="padding:24px;">  
     <p style="{font}font-size:14px;color:#333333;margin:0 0 12px 0;">  
       Please see below for outcome breakdown for today's run.</p>  
     {headline}  
     {outcome_html}  
     {note}

     <h2 style="{font}font-size:16px;color:{navy};margin:28px 0 8px 0;  
                border-bottom:2px solid {navy};padding-bottom:4px;">Exceptions</h2>  
     <p style="{font}font-size:13px;color:#333333;margin:0 0 8px 0;">  
       <b>Business Team</b> to manually print the exceptions listed below.</p>  
     <p style="{font}font-size:13px;color:#333333;margin:0 0 12px 0;">  
       If the Exception Type is listed as anything other than a  
       <b>Business Exception</b> it will be investigated further by the ORCCA Team.</p>  
     {exceptions_html}  
   </td></tr>  
   <tr><td style="padding:12px 24px;background:#f7f7f7;border-top:1px solid #d9d9d9;">  
     <span style="{font}font-size:11px;color:{gray};">This is an automated message.</span>  
   </td></tr>  
  </table>  
 </td></tr>  
</table>  
</body>  
</html>"""

    # ---------- 4. Send ----------  
    def send_email(self, subject: str, plain_body: str, html_body: str) -> None:  
        if not self.cfg.email_to:  
            raise ValueError("No recipient: set the EMAIL_TO (or EMAIL_FROM) environment variable.")

        outlook = win32.Dispatch("Outlook.Application")  
        mail = outlook.CreateItem(0)  
        mail.Subject = subject  
        mail.To = self.cfg.email_to.replace(",", ";")   # Outlook separates with semicolons  
        mail.HTMLBody = html_body  
        # NOTE: do not set mail.Body after HTMLBody; it overwrites the HTML with plain text.  
        mail.Send()

    def deliver(self, subject: str, plain: str, html_body: str) -> None:  
        """Send the email, or just write a preview when dry_run is on."""  
        if self.cfg.dry_run:  
            self.cfg.preview_path.write_text(html_body, encoding="utf-8")  
            logger.info(f"DRY_RUN: email NOT sent. Preview written to {self.cfg.preview_path.resolve()}")  
        else:  
            self.send_email(subject, plain, html_body)  
            logger.info("Summary sent.")  

    # ---------- 5. Orchestrate ----------  
    def build_title(self) -> str:  
        date_str = f"{self.cfg.report_date:%B %d, %Y}"  
        if self.cfg.lookback_days is None:  
            return date_str  
        return f"Last {self.cfg.lookback_days} days (as of {date_str})"

    def run(self) -> None:  
        df = self.load_data()  
        title = self.build_title()  
        subject = f"{self.cfg.title} - {self.cfg.report_date:%m/%d/%Y}"

        if df.empty:  
            msg = "No records found for this period."  
            logger.info(msg)  
            self.deliver(subject, msg, f"<p>{msg}</p>")  
            return

        overall = self.summarize(df)  
        exceptions = self.build_exceptions(df)

        plain = self.format_plain(overall, exceptions, title)  
        html_body = self.format_html(overall, exceptions, title)

        logger.info(plain)  
        self.deliver(subject, plain, html_body)  

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Email the Printing Itemized Statement summary."
    )
    parser.add_argument("--send", action="store_true",
                        help="Actually send the email. Default is a dry run.")
    parser.add_argument("--date",
                        default=datetime.today().strftime("%Y-%m-%d"),
                        help="Report date as YYYY-MM-DD. Default is today.")
    return parser.parse_args(argv)

def cli(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    Summary(SummaryConfig(
        dry_run=not args.send,
        report_date=datetime.strptime(args.date, "%Y-%m-%d"),
    )).run()

def main() -> None:  
    args = parse_args()

    Summary(SummaryConfig(
        dry_run=not args.send,
        report_date=datetime.strptime(args.date, "%Y-%m-%d"),
    )).run()


if __name__ == "__main__":  
    main()  