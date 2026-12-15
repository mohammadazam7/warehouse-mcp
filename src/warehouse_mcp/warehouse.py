"""A DuckDB warehouse that agents can only read through the policy.

The sample data is synthetic (fixed seed, invented names and amounts) so the
server can be tried and tested without a real warehouse. Point Warehouse at
your own DuckDB file to use it on real data.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.policy import Policy

CITIES = ["Toronto", "Mississauga", "Ottawa", "Montreal", "Calgary", "Vancouver"]
CATEGORIES = ["coffee", "tea", "bakery", "equipment"]


def build_sample(path: Path, seed: int = 42, customers: int = 300, orders: int = 2000) -> None:
    """Write a synthetic customers/products/orders database to path."""
    rng = random.Random(seed)
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "create table customers (customer_id integer, name varchar, email varchar,"
            " phone varchar, city varchar, signup_date date)"
        )
        con.execute(
            "create table products (product_id integer, name varchar, category varchar,"
            " price decimal(8,2))"
        )
        con.execute(
            "create table orders (order_id integer, customer_id integer, product_id integer,"
            " quantity integer, total decimal(10,2), order_date date)"
        )
        con.executemany(
            "insert into customers values (?, ?, ?, ?, ?, date '2025-01-01' + ?::integer)",
            [
                (
                    i,
                    f"Customer {i}",
                    f"customer{i}@example.com",
                    f"555-01{i % 100:02d}",
                    rng.choice(CITIES),
                    rng.randrange(0, 600),
                )
                for i in range(1, customers + 1)
            ],
        )
        prices = {i: round(rng.uniform(3, 60), 2) for i in range(1, 41)}
        con.executemany(
            "insert into products values (?, ?, ?, ?)",
            [(i, f"Product {i}", CATEGORIES[i % len(CATEGORIES)], p) for i, p in prices.items()],
        )
        rows = []
        for i in range(1, orders + 1):
            product = rng.randrange(1, 41)
            qty = rng.randrange(1, 6)
            rows.append(
                (
                    i,
                    rng.randrange(1, customers + 1),
                    product,
                    qty,
                    round(prices[product] * qty, 2),
                    rng.randrange(0, 700),
                )
            )
        con.executemany(
            "insert into orders values (?, ?, ?, ?, ?, date '2025-01-01' + ?::integer)", rows
        )
    finally:
        con.close()


@dataclass(frozen=True)
class QueryResult:
    allowed: bool
    reason: str
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[object, ...], ...] = ()


def _today() -> date:
    return datetime.now(UTC).date()


class Warehouse:
    """Read-only access through the policy.

    daily_row_budget, when set, caps how many rows one agent may receive per UTC day.
    max_rows bounds a single answer; the budget stops an agent from paging through a
    whole table one capped query at a time.
    """

    def __init__(
        self,
        path: Path,
        policy: Policy,
        audit: AuditLog,
        daily_row_budget: int | None = None,
        today: Callable[[], date] = _today,
    ) -> None:
        if daily_row_budget is not None and daily_row_budget < 1:
            raise ValueError("daily_row_budget must be at least 1")
        self.policy = policy
        self.audit = audit
        self.daily_row_budget = daily_row_budget
        self._today = today
        self._rows_today: dict[str, int] = {}
        self._day = today()
        self._con = duckdb.connect(str(path), read_only=True)

    def rows_used(self, agent: str) -> int:
        self._roll_day()
        return self._rows_today.get(agent, 0)

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            self._rows_today.clear()

    def close(self) -> None:
        self._con.close()

    def list_tables(self) -> list[str]:
        rows = self._con.execute("select table_name from information_schema.tables").fetchall()
        return sorted(r[0] for r in rows if r[0].lower() in self.policy.allowed_tables)

    def describe_table(self, table: str) -> list[tuple[str, str]]:
        """Column names and types, without blocked columns. Unknown tables give []."""
        if table.lower() not in self.policy.allowed_tables:
            return []
        rows = self._con.execute(
            "select column_name, data_type from information_schema.columns"
            " where lower(table_name) = ? order by ordinal_position",
            [table.lower()],
        ).fetchall()
        return [(c, t) for c, t in rows if c.lower() not in self.policy.blocked_columns]

    def query(self, sql: str, agent: str = "unknown") -> QueryResult:
        decision = self.policy.check(sql)
        if not decision.allowed or decision.sql is None:
            self.audit.record(agent, sql, allowed=False, reason=decision.reason, rows=0)
            return QueryResult(False, decision.reason)
        remaining = None
        if self.daily_row_budget is not None:
            remaining = self.daily_row_budget - self.rows_used(agent)
            if remaining <= 0:
                reason = (
                    f"daily row budget of {self.daily_row_budget} used; it resets at midnight UTC"
                )
                self.audit.record(agent, sql, allowed=False, reason=reason, rows=0)
                return QueryResult(False, reason)
        try:
            cur = self._con.execute(decision.sql)
            columns = tuple(d[0] for d in cur.description)
            fetched = cur.fetchall() if remaining is None else cur.fetchmany(remaining)
            rows = tuple(tuple(r) for r in fetched)
        except duckdb.Error as err:
            reason = f"query failed: {err}"
            self.audit.record(agent, sql, allowed=False, reason=reason, rows=0)
            return QueryResult(False, reason)
        if self.daily_row_budget is not None:
            self._rows_today[agent] = self.rows_used(agent) + len(rows)
        self.audit.record(agent, sql, allowed=True, reason="ok", rows=len(rows))
        return QueryResult(True, "ok", columns, rows)
