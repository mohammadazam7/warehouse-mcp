from collections.abc import Iterator
from pathlib import Path

import pytest

from warehouse_mcp.audit import AuditLog
from warehouse_mcp.policy import Policy
from warehouse_mcp.warehouse import Warehouse, build_sample

POLICY = Policy(
    allowed_tables=frozenset({"customers", "orders", "products"}),
    blocked_columns=frozenset({"email", "phone"}),
    max_rows=50,
)


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("wh") / "sample.duckdb"
    build_sample(path, customers=40, orders=200)
    return path


@pytest.fixture
def wh(db: Path, tmp_path: Path) -> Iterator[Warehouse]:
    w = Warehouse(db, POLICY, AuditLog(tmp_path / "audit.jsonl", clock=lambda: "T"))
    yield w
    w.close()


def test_lists_only_allowed_tables(wh: Warehouse) -> None:
    assert wh.list_tables() == ["customers", "orders", "products"]


def test_describe_hides_blocked_columns(wh: Warehouse) -> None:
    cols = [c for c, _ in wh.describe_table("customers")]
    assert "city" in cols and "email" not in cols and "phone" not in cols


def test_describe_unknown_table_is_empty(wh: Warehouse) -> None:
    assert wh.describe_table("payroll") == []


def test_allowed_query_returns_capped_rows(wh: Warehouse) -> None:
    out = wh.query("select order_id, total from orders", agent="a1")
    assert out.allowed and out.columns == ("order_id", "total")
    assert len(out.rows) == 50


def test_aggregate_query(wh: Warehouse) -> None:
    out = wh.query("select count(*) as n from orders")
    assert out.allowed and out.rows == ((200,),)


def test_refused_query_is_audited(wh: Warehouse) -> None:
    out = wh.query("select email from customers", agent="a2")
    assert not out.allowed
    (entry,) = wh.audit.entries()
    assert entry == {
        "ts": "T",
        "agent": "a2",
        "sql": "select email from customers",
        "allowed": False,
        "reason": "column 'email' is blocked",
        "rows": 0,
    }


def test_allowed_query_audit_counts_rows(wh: Warehouse) -> None:
    wh.query("select product_id from products limit 3", agent="a3")
    (entry,) = wh.audit.entries()
    assert entry["allowed"] is True and entry["rows"] == 3


def test_runtime_error_is_refused_not_raised(wh: Warehouse) -> None:
    out = wh.query("select no_such_column from orders")
    assert not out.allowed and out.reason.startswith("query failed")


def test_connection_is_read_only(db: Path, tmp_path: Path) -> None:
    import duckdb

    w = Warehouse(db, POLICY, AuditLog(tmp_path / "a.jsonl"))
    with pytest.raises(duckdb.Error):
        w._con.execute("delete from orders")
    w.close()


def test_sample_is_deterministic(tmp_path: Path) -> None:
    import duckdb

    a, b = tmp_path / "a.duckdb", tmp_path / "b.duckdb"
    build_sample(a, customers=10, orders=20)
    build_sample(b, customers=10, orders=20)
    q = "select sum(total) from orders"
    assert (
        duckdb.connect(str(a)).execute(q).fetchone() == duckdb.connect(str(b)).execute(q).fetchone()
    )
