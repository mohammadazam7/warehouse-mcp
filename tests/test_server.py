import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.config import load
from warehouse_mcp.policy import Policy
from warehouse_mcp.server import build_server
from warehouse_mcp.warehouse import Warehouse, build_sample


@pytest.fixture
def server(tmp_path: Path) -> Iterator[Any]:
    db = tmp_path / "w.duckdb"
    build_sample(db, customers=20, orders=60)
    policy = Policy(frozenset({"orders", "customers"}), frozenset({"email", "phone"}), 10)
    wh = Warehouse(db, policy, AuditLog(tmp_path / "audit.jsonl"))
    yield build_server(wh, agent="test-agent")
    wh.close()


def call(server: Any, name: str, args: dict[str, Any]) -> Any:
    result = asyncio.run(server.call_tool(name, args))
    return result.structured_content


def test_exposes_three_tools(server: Any) -> None:
    names = sorted(t.name for t in asyncio.run(server.list_tools()))
    assert names == ["describe_table", "list_tables", "run_query"]


def test_list_tables(server: Any) -> None:
    assert call(server, "list_tables", {}) == {"result": ["customers", "orders"]}


def test_describe_hides_blocked(server: Any) -> None:
    out = call(server, "describe_table", {"table": "customers"})
    names = [c["name"] for c in out["columns"]]
    assert "email" not in names and "city" in names


def test_describe_unknown(server: Any) -> None:
    assert "error" in call(server, "describe_table", {"table": "products"})


def test_run_query_rows_are_json_and_capped(server: Any) -> None:
    out = call(server, "run_query", {"sql": "select order_id, total, order_date from orders"})
    assert out["allowed"] and out["row_count"] == 10 and out["max_rows"] == 10
    assert all(isinstance(v, int | str) for row in out["rows"] for v in row)


def test_run_query_refusal_carries_reason(server: Any) -> None:
    out = call(server, "run_query", {"sql": "select phone from customers"})
    assert out == {"allowed": False, "reason": "column 'phone' is blocked"}


def test_config_loads_relative_paths(tmp_path: Path) -> None:
    cfg_file = tmp_path / "w.toml"
    cfg_file.write_text(
        'database = "data/w.duckdb"\n[policy]\nallowed_tables = ["Orders"]\n'
        'blocked_columns = ["Email"]\nmax_rows = 25\n'
    )
    cfg = load(cfg_file)
    assert cfg.database == tmp_path / "data" / "w.duckdb"
    assert cfg.policy.allowed_tables == {"orders"} and cfg.policy.blocked_columns == {"email"}
    assert cfg.policy.max_rows == 25


@pytest.mark.parametrize(
    "text", ["[policy]\nmax_rows = 5\n", "[policy]\nallowed_tables = []\n", "database = 'x'\n"]
)
def test_config_rejects_missing_or_empty_tables(tmp_path: Path, text: str) -> None:
    f = tmp_path / "bad.toml"
    f.write_text(text)
    with pytest.raises(ValueError):
        load(f)


def test_config_reads_daily_row_budget(tmp_path: Path) -> None:
    f = tmp_path / "w.toml"
    f.write_text('[policy]\nallowed_tables = ["orders"]\ndaily_row_budget = 300\n')
    assert load(f).daily_row_budget == 300
    f.write_text('[policy]\nallowed_tables = ["orders"]\n')
    assert load(f).daily_row_budget is None


@pytest.mark.parametrize("value", ["0", "-5", '"many"', "true"])
def test_config_rejects_bad_budget(tmp_path: Path, value: str) -> None:
    f = tmp_path / "w.toml"
    f.write_text(f'[policy]\nallowed_tables = ["orders"]\ndaily_row_budget = {value}\n')
    with pytest.raises(ValueError, match="daily_row_budget"):
        load(f)
