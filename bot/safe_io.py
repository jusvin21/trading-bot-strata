"""
bot/safe_io.py - save the account files so that a crash can never leave half a file.

An ATOMIC write goes to a temporary file first and is then swapped in with os.replace(). If the
laptop dies at any moment, the file on disk is either the whole old version or the whole new one.
Before the swap, the old version is copied to a backups/ folder next to it; the newest 30 are kept.

CODING IDEAS: atomic replace, fsync (ask the disk to really write), rotating backups.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path

KEEP = 30


def _replace(tmp: Path, path: Path) -> None:
    for i in range(10):                    # Windows refuses the swap while another program reads the file
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 9:
                raise
            time.sleep(0.2)


def write_atomic(path, text: str) -> None:
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save_account(path, text: str, keep: int = KEEP) -> bool:
    """Back up the current file, then swap in the new text. Returns False if nothing changed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") == text:
            return False
        folder = path.parent / "backups"
        folder.mkdir(exist_ok=True)
        shutil.copy2(path, folder / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}{path.suffix}")
        for old in sorted(folder.glob(f"{path.stem}_*{path.suffix}"))[:-keep]:
            old.unlink()
    write_atomic(path, text)
    return True
