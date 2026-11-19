# pc_vision/command_logger.py
"""
Verifiable operational logging (BENAX exam feature e).

Appends every published motion command to a CSV with:
    iso_time, epoch, speaker_id, confidence, command

The CSV is the audit trail demonstrated to assessors as evidence that
the system recognised the enrolled speaker and issued motor commands.
"""

from __future__ import annotations
import csv
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import COMMAND_LOG_CSV

_HEADER = ["iso_time", "epoch", "speaker_id", "confidence", "command"]


class CommandLogger:
    """Append-only CSV logger for published motion commands."""

    def __init__(self, csv_path: str = COMMAND_LOG_CSV):
        self.path = Path(csv_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write header once if the file is new/empty.
        if not self.path.exists() or self.path.stat().st_size == 0:
            with self.path.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(_HEADER)
        self._count = 0

    def log(self, speaker_id: Optional[str], confidence: float, command: str) -> None:
        epoch = time.time()
        row = [
            datetime.fromtimestamp(epoch).isoformat(timespec="milliseconds"),
            f"{epoch:.3f}",
            speaker_id or "UNKNOWN",
            f"{float(confidence):.3f}",
            command,
        ]
        with self.path.open("a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(row)
        self._count += 1

    @property
    def count(self) -> int:
        return self._count
