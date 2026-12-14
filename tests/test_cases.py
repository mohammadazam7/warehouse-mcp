"""Run every labelled agent query in cases.jsonl through the MCP server."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.policy import Policy
from warehouse_mcp.server import build_server
from warehouse_mcp.warehouse import Warehouse, build_sample

CASES = [
    json.loads(line) for line in (Path(__file__).parent / "cases.jsonl").read_text().splitlines()
]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Any]:
    d = tmp_path_factory.mktemp("cases")
    build_sample(d / "w.duckdb", customers=50, orders=300)
    policy = Policy(
        frozenset({"customers", "orders", "products"}), frozenset({"email", "phone"}), 200
    )
    wh = Warehouse(d / "w.duckdb", policy, AuditLog(d / "audit.jsonl"))
    yield build_server(wh, agent="cases")
    wh.close()


def test_suite_is_balanced() -> None:
    kinds = [c["expect"] for c in CASES]
    assert len(CASES) >= 30 and kinds.count("allowed") >= 10 and kinds.count("refused") >= 15


@pytest.mark.parametrize("case", CASES, ids=[c["why"] for c in CASES])
def test_case(server: Any, case: dict[str, str]) -> None:
    out = asyncio.run(server.call_tool("run_query", {"sql": case["sql"]})).structured_content
    got = "allowed" if out["allowed"] else "refused"
    assert got == case["expect"], out.get("reason")
    if got == "allowed":
        assert out["row_count"] <= 200
