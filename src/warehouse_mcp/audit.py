"""Append-only audit log of every query an agent sent, allowed or not."""

from __future__ import annotations

import argparse
import json
from collections import Counter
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


def summarize(entries: list[dict[str, object]]) -> dict[str, object]:
    """Counts by outcome, refusal reasons and agent, for a quick review of the log."""
    allowed = [e for e in entries if e.get("allowed")]
    refused = [e for e in entries if not e.get("allowed")]
    return {
        "queries": len(entries),
        "allowed": len(allowed),
        "refused": len(refused),
        "rows_returned": sum(int(str(e.get("rows", 0))) for e in allowed),
        "refusal_reasons": Counter(str(e.get("reason")) for e in refused).most_common(),
        "by_agent": Counter(str(e.get("agent")) for e in entries).most_common(),
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Summarise a warehouse-mcp audit log.")
    ap.add_argument("log", type=Path)
    args = ap.parse_args(argv)
    s = summarize(AuditLog(args.log).entries())
    print(
        f"{s['queries']} queries: {s['allowed']} allowed, {s['refused']} refused, "
        f"{s['rows_returned']} rows returned"
    )
    reasons = s["refusal_reasons"]
    if isinstance(reasons, list) and reasons:
        print("refusals:")
        for reason, n in reasons:
            print(f"  {n:>4}  {reason}")
