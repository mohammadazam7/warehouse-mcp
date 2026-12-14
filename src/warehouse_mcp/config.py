"""Load the warehouse path and policy from a TOML file.

Example::

    database = "warehouse.duckdb"
    audit_log = "audit.jsonl"

    [policy]
    allowed_tables = ["customers", "orders", "products"]
    blocked_columns = ["email", "phone"]
    max_rows = 200
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from warehouse_mcp.policy import Policy


@dataclass(frozen=True)
class Config:
    database: Path
    audit_log: Path
    policy: Policy


def load(path: Path) -> Config:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    try:
        raw = data["policy"]
        tables = raw["allowed_tables"]
    except KeyError as err:
        raise ValueError(f"{path}: missing required key {err}") from None
    if not tables:
        raise ValueError(f"{path}: allowed_tables cannot be empty")
    policy = Policy(
        allowed_tables=frozenset(t.lower() for t in tables),
        blocked_columns=frozenset(c.lower() for c in raw.get("blocked_columns", [])),
        max_rows=int(raw.get("max_rows", 200)),
    )
    return Config(
        database=base / data.get("database", "warehouse.duckdb"),
        audit_log=base / data.get("audit_log", "audit.jsonl"),
        policy=policy,
    )
