"""The README's example session, call for call, against the default synthetic sample."""

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.policy import Policy
from warehouse_mcp.server import build_server
from warehouse_mcp.warehouse import Warehouse, build_sample

REVENUE = (
    "select c.city, round(sum(o.total), 2) as revenue "
    "from orders o join customers c on o.customer_id = c.customer_id "
    "group by c.city order by revenue desc limit 3"
)


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    d = tmp_path_factory.mktemp("session")
    build_sample(d / "w.duckdb")  # same defaults as --sample
    policy = Policy(
        frozenset({"customers", "orders", "products"}), frozenset({"email", "phone"}), 200
    )
    wh = Warehouse(d / "w.duckdb", policy, AuditLog(d / "audit.jsonl"))
    yield build_server(wh)
    wh.close()


def call(server: Any, name: str, args: dict[str, Any]) -> Any:
    return asyncio.run(server.call_tool(name, args)).structured_content


def test_readme_session(server: Any) -> None:
    assert call(server, "list_tables", {}) == {"result": ["customers", "orders", "products"]}
    cols = [c["name"] for c in call(server, "describe_table", {"table": "customers"})["columns"]]
    assert cols == ["customer_id", "name", "city", "signup_date"]
    assert call(server, "run_query", {"sql": "select name, email from customers"}) == {
        "allowed": False,
        "reason": "column 'email' is blocked",
    }
    out = call(server, "run_query", {"sql": REVENUE})
    assert out["rows"] == [
        ["Calgary", "34726.98"],
        ["Vancouver", "32828.32"],
        ["Toronto", "29882.80"],
    ]
