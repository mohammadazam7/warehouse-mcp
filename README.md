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

`opentelemetry-api` is held below 1.46 in `constraints.txt`; the lock file is
compiled with it.

## License

MIT
