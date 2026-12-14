"""Query policy: decide whether an agent's SQL may run, and how.

Every query an agent sends goes through check(). It is parsed (not matched
with regexes), and refused unless it is a single read-only SELECT over
allowed tables that does not touch a blocked column. Accepted queries get a
LIMIT so an agent can never pull a whole table into its context.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

WRITE_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Copy,
)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    sql: str | None = None  # the rewritten SQL to run, when allowed


@dataclass(frozen=True)
class Policy:
    allowed_tables: frozenset[str]
    blocked_columns: frozenset[str] = field(default_factory=frozenset)
    max_rows: int = 200

    def __post_init__(self) -> None:
        if self.max_rows < 1:
            raise ValueError("max_rows must be at least 1")

    def check(self, sql: str) -> Decision:
        try:
            statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
        except ParseError as err:
            return Decision(False, f"could not parse the query: {err.errors[0]['description']}")
        if len(statements) != 1:
            return Decision(False, "send exactly one statement")
        tree = statements[0]

        if not isinstance(tree, exp.Query):
            return Decision(False, "only SELECT queries are allowed")
        for node in tree.walk():
            if isinstance(node, WRITE_NODES):
                return Decision(False, f"{node.key.upper()} is not allowed")

        ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
        for table in tree.find_all(exp.Table):
            if not isinstance(table.this, exp.Identifier):
                return Decision(False, "table functions (read_csv and similar) are not allowed")
            name = table.name.lower()
            schema = table.db.lower()
            if not schema and name in ctes:
                continue
            if schema not in ("", "main") or name not in self.allowed_tables:
                shown = f"{table.db}.{table.name}" if table.db else table.name
                return Decision(False, f"table '{shown}' is not available")

        for column in tree.find_all(exp.Column):
            if column.name.lower() in self.blocked_columns:
                return Decision(False, f"column '{column.name}' is blocked")
        if self.blocked_columns and _star_over_base_table(tree, ctes):
            return Decision(False, "SELECT * is not allowed here; name the columns you need")

        limited = self._apply_limit(tree)
        return Decision(True, "ok", limited.sql(dialect="duckdb"))

    def _apply_limit(self, tree: exp.Query) -> exp.Query:
        current = tree.args.get("limit")
        if isinstance(current, exp.Limit):
            value = current.expression
            if isinstance(value, exp.Literal) and value.is_int and int(value.name) <= self.max_rows:
                return tree
        return tree.limit(self.max_rows)


def _star_over_base_table(tree: exp.Query, ctes: set[str]) -> bool:
    """True if some SELECT * reads a real table directly (not a CTE built from named columns)."""
    for select in tree.find_all(exp.Select):
        if not any(
            isinstance(p, exp.Star) or (isinstance(p, exp.Column) and p.is_star)
            for p in select.expressions
        ):
            continue
        sources: list[exp.Expression] = []
        if (from_ := select.args.get("from_") or select.args.get("from")) is not None:
            sources.append(from_.this)
        sources.extend(j.this for j in select.args.get("joins") or [])
        for src in sources:
            if isinstance(src, exp.Table) and src.name.lower() not in ctes:
                return True
    return False
