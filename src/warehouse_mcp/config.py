"""Load the warehouse path and policy from a TOML file.

Example::

    database = "warehouse.duckdb"
    audit_log = "audit.jsonl"

    [policy]
    allowed_tables = ["customers", "orders", "products"]
    blocked_columns = ["email", "phone"]
    max_rows = 200
    daily_row_budget = 5000   # optional: rows one agent may receive per UTC day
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
    daily_row_budget: int | None = None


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
    budget = raw.get("daily_row_budget")
    if budget is not None and (
        isinstance(budget, bool) or not isinstance(budget, int) or budget < 1
    ):
        raise ValueError(f"{path}: daily_row_budget must be a whole number of at least 1")
    return Config(
        database=base / data.get("database", "warehouse.duckdb"),
        audit_log=base / data.get("audit_log", "audit.jsonl"),
        policy=policy,
        daily_row_budget=budget,
    )
