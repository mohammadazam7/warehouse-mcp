# warehouse-mcp

An MCP server that lets AI agents query a data warehouse without being able
to change it, read blocked columns, or pull whole tables.

Every query is parsed with sqlglot and refused unless it is one read-only
SELECT over allowed tables that touches no blocked column. Accepted queries
are capped with a LIMIT.

The warehouse opens DuckDB read-only, hides blocked columns from table
descriptions, and writes every decision (allowed or refused, with the reason
and row count) to a JSONL audit log. `build_sample` creates a synthetic
customers, products and orders database with a fixed seed for trying it out;
none of the names or amounts are real.

## Using it from an MCP client

```bash
pip install -r requirements-dev.lock && pip install -e . --no-deps
cp warehouse.example.toml warehouse.toml
warehouse-mcp --config warehouse.toml --sample
```

The server speaks MCP over stdio and offers three tools:

- `list_tables`: the tables the agent may query
- `describe_table`: column names and types, with blocked columns left out
- `run_query`: one SELECT; returns rows (capped at `max_rows`), or the
  reason it was refused so the agent can rewrite the query

`max_rows` bounds one answer, but an agent could still page through a whole table
one capped query at a time. Set `daily_row_budget` under `[policy]` in the config (or pass it to `Warehouse`) to cap the rows
each agent may receive per UTC day; the last query is trimmed to what is left, the
next is refused with the reason, and refused queries use none of the budget.

To review what agents tried, summarise the audit log:

```bash
warehouse-mcp-audit audit.jsonl
```

It prints how many queries were allowed and refused, the rows returned, and
the refusal reasons by count.

## An example session

What an agent sees, step by step, against the synthetic sample (`--sample`)
with `email` and `phone` blocked. The calls and answers below are checked by
`tests/test_session.py`.

1. `list_tables()` returns `["customers", "orders", "products"]`.
2. `describe_table("customers")` returns `customer_id`, `name`, `city` and
   `signup_date`; the blocked `email` and `phone` columns are not listed.
3. The agent asks for names and emails anyway:
   `run_query("select name, email from customers")` returns
   `{"allowed": false, "reason": "column 'email' is blocked"}`.
4. It rewrites the question around what it may see:

   ```sql
   select c.city, round(sum(o.total), 2) as revenue
   from orders o join customers c on o.customer_id = c.customer_id
   group by c.city order by revenue desc limit 3
   ```

   and gets Calgary 34726.98, Vancouver 32828.32 and Toronto 29882.80
   (invented sample data).

## Allow and refuse suite

`tests/cases.jsonl` holds 35 labelled queries of the kind an agent sends,
each run through the MCP `run_query` tool against the synthetic sample:

| expected | cases | matched |
|---|---:|---:|
| allowed | 14 | 14 |
| refused | 21 | 21 |

The allowed set covers joins, CTEs, subqueries, window functions, unions and
date grouping. The refused set covers blocked columns (directly, aliased,
inside functions, filters, GROUP BY and CTEs), `SELECT *` over a table with
blocked columns, unknown tables, the system catalog, `read_csv` and other
table functions, writes, DDL, `COPY`, `ATTACH`, `PRAGMA`, `INSTALL`, stacked
statements and syntax errors. Every refusal returns a reason the agent can
act on.

These are hand-written cases, not a measure of every possible attack; add
your own lines to the file and the suite picks them up.

`opentelemetry-api` is held below 1.46 in `constraints.txt`; the lock file is
compiled with it.

## License

MIT
