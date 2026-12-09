"""Resumable runs: each finished item is appended to a JSONL file as soon as it completes.

A paid run that fails part-way is restarted with the same file; items already recorded are
skipped, so nothing that was paid for is lost or paid for twice.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


class ResumableRun:
    def __init__(self, path: Path):
        self.path = path
        self.results: dict[str, Any] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.results[rec["key"]] = rec["result"]

    def done(self, key: str) -> bool:
        return key in self.results

    def record(self, key: str, result: Any) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"key": key, "result": result}) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.results[key] = result

    def run(self, keys: Iterable[str], work: Callable[[str], Any]) -> dict[str, Any]:
        """Call work(key) for each key not yet recorded. Returns every result, old and new."""
        for key in keys:
            if not self.done(key):
                self.record(key, work(key))
        return self.results
