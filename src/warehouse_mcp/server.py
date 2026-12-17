"""MCP tools over the warehouse: list_tables, describe_table and run_query.

Run it over stdio for an MCP client:

    warehouse-mcp --config warehouse.toml

or build a synthetic sample database first with --sample.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.config import load
from warehouse_mcp.warehouse import Warehouse, build_sample

INSTRUCTIONS = (
    "Read-only access to a data warehouse. Call list_tables, then describe_table, then "
    "run_query with a single SELECT. Some columns are blocked and results are capped; "
    "a refused query returns the reason so you can rewrite it."
)


def build_server(warehouse: Warehouse, agent: str = "mcp-client") -> MCPServer:
    server = MCPServer("warehouse-mcp", instructions=INSTRUCTIONS)

    @server.tool(description="List the tables you may query.")
    def list_tables() -> list[str]:
        return warehouse.list_tables()

    @server.tool(description="Column names and types of one table (blocked columns are hidden).")
    def describe_table(table: str) -> dict[str, Any]:
        cols = warehouse.describe_table(table)
        if not cols:
            return {"table": table, "error": f"table '{table}' is not available"}
        return {"table": table, "columns": [{"name": c, "type": t} for c, t in cols]}

    @server.tool(
        description="Run one read-only SELECT. Returns rows, or the reason it was refused."
    )
    def run_query(sql: str) -> dict[str, Any]:
        out = warehouse.query(sql, agent=agent)
        if not out.allowed:
            return {"allowed": False, "reason": out.reason}
        return {
            "allowed": True,
            "columns": list(out.columns),
            "rows": [[_jsonable(v) for v in row] for row in out.rows],
            "row_count": len(out.rows),
            "max_rows": warehouse.policy.max_rows,
        }

    return server


def _jsonable(value: object) -> object:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)  # dates and decimals


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Read-only warehouse access for AI agents over MCP.")
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--sample", action="store_true", help="create a synthetic sample database")
    args = ap.parse_args(argv)
    cfg = load(args.config)
    if args.sample and not cfg.database.exists():
        build_sample(cfg.database)
    warehouse = Warehouse(
        cfg.database, cfg.policy, AuditLog(cfg.audit_log), daily_row_budget=cfg.daily_row_budget
    )
    try:
        build_server(warehouse).run("stdio")
    finally:
        warehouse.close()


if __name__ == "__main__":
    main()
