"""Append-only audit log of every query an agent sent, allowed or not."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class AuditLog:
    path: Path
    clock: Callable[[], str] = field(default=_now)

    def record(self, agent: str, sql: str, *, allowed: bool, reason: str, rows: int) -> None:
        entry = {
            "ts": self.clock(),
            "agent": agent,
            "sql": sql,
            "allowed": allowed,
            "reason": reason,
            "rows": rows,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def entries(self) -> list[dict[str, object]]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
