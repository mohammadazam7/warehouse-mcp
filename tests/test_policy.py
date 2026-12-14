import pytest

from warehouse_mcp.policy import Policy

P = Policy(
    allowed_tables=frozenset({"orders", "customers"}),
    blocked_columns=frozenset({"email", "phone"}),
    max_rows=100,
)


def test_plain_select_gets_a_limit() -> None:
    d = P.check("select order_id, total from orders")
    assert d.allowed
    assert d.sql is not None and "LIMIT 100" in d.sql


def test_smaller_limit_is_kept() -> None:
    d = P.check("select order_id from orders limit 5")
    assert d.allowed and d.sql is not None
    assert "LIMIT 5" in d.sql and "LIMIT 100" not in d.sql


def test_larger_limit_is_capped() -> None:
    d = P.check("select order_id from orders limit 5000")
    assert d.allowed and d.sql is not None
    assert "LIMIT 100" in d.sql


@pytest.mark.parametrize(
    "sql",
    [
        "delete from orders",
        "update orders set total = 0",
        "insert into orders values (1)",
        "drop table orders",
        "create table x as select 1",
        "copy orders to 'out.csv'",
    ],
)
def test_writes_are_refused(sql: str) -> None:
    assert not P.check(sql).allowed


def test_two_statements_are_refused() -> None:
    d = P.check("select 1 from orders; delete from orders")
    assert not d.allowed and "one statement" in d.reason


def test_unknown_table_is_refused() -> None:
    d = P.check("select * from payroll")
    assert not d.allowed and "payroll" in d.reason


def test_blocked_column_is_refused_even_aliased() -> None:
    d = P.check("select c.email as contact from customers c")
    assert not d.allowed and "email" in d.reason


def test_star_refused_when_columns_are_blocked() -> None:
    assert not P.check("select * from customers").allowed


def test_cte_names_are_not_treated_as_tables() -> None:
    d = P.check("with big as (select order_id from orders where total > 50) select * from big")
    assert d.allowed


def test_join_over_allowed_tables() -> None:
    sql = (
        "select c.city, sum(o.total) from orders o "
        "join customers c on o.customer_id = c.customer_id group by c.city"
    )
    assert P.check(sql).allowed


def test_garbage_is_refused_with_a_reason() -> None:
    d = P.check("selec order_id frm orders")
    assert not d.allowed and d.reason


def test_bad_config() -> None:
    with pytest.raises(ValueError):
        Policy(allowed_tables=frozenset({"a"}), max_rows=0)


def test_table_function_is_refused_with_a_clear_reason() -> None:
    d = P.check("select * from read_csv('/etc/passwd')")
    assert not d.allowed and "table functions" in d.reason


def test_other_schema_is_refused_and_named() -> None:
    d = P.check("select table_name from information_schema.tables")
    assert not d.allowed and "information_schema.tables" in d.reason


def test_main_schema_is_the_same_table() -> None:
    assert P.check("select order_id from main.orders").allowed
