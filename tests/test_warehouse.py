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


class Day:
    def __init__(self) -> None:
        self.d = __import__("datetime").date(2026, 12, 15)

    def __call__(self):  # type: ignore[no-untyped-def]
        return self.d


def test_daily_row_budget_trims_then_refuses(db: Path, tmp_path: Path) -> None:
    w = Warehouse(db, POLICY, AuditLog(tmp_path / "a.jsonl"), daily_row_budget=70)
    first = w.query("select order_id from orders", agent="a")  # 50, the max_rows cap
    second = w.query("select order_id from orders", agent="a")  # only 20 left
    third = w.query("select order_id from orders", agent="a")
    assert (len(first.rows), len(second.rows)) == (50, 20)
    assert not third.allowed and "daily row budget of 70" in third.reason
    assert w.rows_used("a") == 70
    w.close()


def test_budget_is_per_agent_and_resets_next_day(db: Path, tmp_path: Path) -> None:
    day = Day()
    w = Warehouse(db, POLICY, AuditLog(tmp_path / "a.jsonl"), daily_row_budget=10, today=day)
    w.query("select order_id from orders", agent="a")
    assert not w.query("select order_id from orders", agent="a").allowed
    assert len(w.query("select order_id from orders", agent="b").rows) == 10
    day.d = day.d.replace(day=16)
    assert w.rows_used("a") == 0
    assert w.query("select order_id from orders", agent="a").allowed
    w.close()


def test_refused_queries_do_not_use_budget(db: Path, tmp_path: Path) -> None:
    w = Warehouse(db, POLICY, AuditLog(tmp_path / "a.jsonl"), daily_row_budget=5)
    w.query("select email from customers", agent="a")
    assert w.rows_used("a") == 0
    w.close()


def test_bad_budget(db: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        Warehouse(db, POLICY, AuditLog(tmp_path / "a.jsonl"), daily_row_budget=0)
