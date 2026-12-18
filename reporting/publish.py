"""Copy the finished dashboard to extra folders (e.g. a OneDrive-synced SharePoint library)."""  
from __future__ import annotations

import contextlib  
import shutil  
from collections.abc import Iterable  
from pathlib import Path

from loguru import logger

LATEST_FILE_NAME = "Printing_Itemized_Statement_Dashboard_Latest.html"


def copy_to_destinations(source: Path, destinations: Iterable[Path],  
                         file_name: str = LATEST_FILE_NAME) -> list[Path]:  
    """Copy source into each destination folder as file_name, overwriting any existing file.

    Every destination is tried, even if an earlier one fails.  
    Returns the folders that failed (an empty list means every copy succeeded).  
    """  
    failed: list[Path] = []  
    for folder in destinations:  
        target = folder / file_name  
        temp = folder / f"{file_name}.tmp"  
        try:  
            if not folder.is_dir():  
                raise FileNotFoundError(f"folder does not exist or is not reachable: {folder}")  
            # Copy under a temporary name, then swap it in, so OneDrive never uploads a half-written file.  
            shutil.copyfile(source, temp)  
            temp.replace(target)  
            logger.info("Copied dashboard to {}", target)  
        except OSError as exc:  
            logger.error("Could not copy dashboard to {}: {}", folder, exc)  
            with contextlib.suppress(OSError):  
                temp.unlink(missing_ok=True)  # tidy up a partial temp file if one was left behind  
            failed.append(folder)  
    return failed  