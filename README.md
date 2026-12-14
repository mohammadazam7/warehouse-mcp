# warehouse-mcp

An MCP server that lets AI agents query a data warehouse without being able
to change it, read blocked columns, or pull whole tables.

Every query is parsed with sqlglot and refused unless it is one read-only
SELECT over allowed tables that touches no blocked column. Accepted queries
are capped with a LIMIT.

Early version: the query policy works now; the DuckDB warehouse, audit log
and MCP tools come next.

## License

MIT
