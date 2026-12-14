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

Early version: the MCP tools come next.

## License

MIT
