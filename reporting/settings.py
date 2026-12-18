"""Dashboard settings. Paths come from .env; display settings are constants."""  
from __future__ import annotations

import os  
from dataclasses import dataclass  
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)  
class Settings:  
    reports_dir: Path  
    output_dir: Path  
    copy_dirs: tuple[Path, ...] = ()   # folders that get a "Latest" copy when --copy is used  
    title: str = "Printing Itemized Statement Dashboard"  
    window_days: int = 30  
    target_success_rate: float = 95.0  
    top_n_reasons: int = 10


def _require_path(name: str) -> Path:  
    value = os.getenv(name, "").strip()  
    if not value:  
        raise RuntimeError(f"{name} is not set. Add it to your .env file (see .env.example).")  
    return Path(value)


def parse_path_list(value: str | None) -> tuple[Path, ...]:  
    """Split a ';'-separated list of folders. Blank or missing means no folders."""  
    if not value:  
        return ()  
    return tuple(Path(part.strip()) for part in value.split(";") if part.strip())


def load_settings() -> Settings:  
    # Searches upward from this file, so it finds the repo-root .env.  
    # Variables already set in the environment take precedence.  
    load_dotenv()  
    return Settings(  
        reports_dir=_require_path("DASHBOARD_REPORTS_DIR"),  
        output_dir=_require_path("DASHBOARD_OUTPUT_DIR"),  
        copy_dirs=parse_path_list(os.getenv("DASHBOARD_COPY_DIR")),  
    )  