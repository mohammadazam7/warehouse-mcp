from pathlib import Path

import pytest

from warehouse_mcp.audit import AuditLog, main, summarize


def test_summarize_counts(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "a.jsonl", clock=lambda: "T")
    log.record("a1", "select 1", allowed=True, reason="ok", rows=3)
    log.record("a1", "select email", allowed=False, reason="column 'email' is blocked", rows=0)
    log.record("a2", "select phone", allowed=False, reason="column 'phone' is blocked", rows=0)
    log.record("a2", "select email", allowed=False, reason="column 'email' is blocked", rows=0)
    s = summarize(log.entries())
    assert (s["queries"], s["allowed"], s["refused"], s["rows_returned"]) == (4, 1, 3, 3)
    assert s["refusal_reasons"] == [
        ("column 'email' is blocked", 2),
        ("column 'phone' is blocked", 1),
    ]
    assert s["by_agent"] == [("a1", 2), ("a2", 2)]


def test_empty_log(tmp_path: Path) -> None:
    s = summarize(AuditLog(tmp_path / "missing.jsonl").entries())
    assert s["queries"] == 0 and s["refusal_reasons"] == []


def test_cli_prints_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = AuditLog(tmp_path / "a.jsonl")
    log.record(
        "a", "delete from t", allowed=False, reason="only SELECT queries are allowed", rows=0
    )
    main([str(log.path)])
    out = capsys.readouterr().out
    assert "1 queries: 0 allowed, 1 refused" in out and "only SELECT" in out
