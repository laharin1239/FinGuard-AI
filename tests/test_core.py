from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
import subprocess
import sys

from evaluation.make_cases import build_cases
from finguard.config import Settings
from finguard.database import connect, initialize
from finguard.seed_data import generate
from finguard.sql_guard import UnsafeQuery, execute_readonly, validate_sql
from finguard.workflow import FinGuardAgent

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def project_data(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "demo.sqlite"
    generate(db_path, seed=20261223, payment_count=800)
    return db_path, ROOT / "policies" / "risk_policies.json"


def test_seed_is_reproducible(project_data: tuple[Path, Path]) -> None:
    db_path, _ = project_data
    first = connect(db_path, readonly=True)
    counts = tuple(first.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                   for table in ("payments", "refunds", "chargebacks"))
    first.close()
    generate(db_path, seed=20261223, payment_count=800)
    second = connect(db_path, readonly=True)
    repeated = tuple(second.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                     for table in ("payments", "refunds", "chargebacks"))
    second.close()
    assert counts == repeated


@pytest.mark.parametrize("query", [
    "DELETE FROM payments",
    "SELECT * FROM customers",
    "SELECT email FROM customers",
    "SELECT amount FROM payments; DELETE FROM payments",
    "SELECT amount FROM payments UNION SELECT amount FROM refunds",
    "SELECT password_hash FROM customers",
])
def test_rejects_unsafe_sql(query: str) -> None:
    with pytest.raises(UnsafeQuery):
        validate_sql(query)


def test_readonly_select_enforces_limit_and_readonly_mode(project_data: tuple[Path, Path]) -> None:
    db_path, _ = project_data
    result = execute_readonly(db_path, "SELECT transaction_id FROM payments", max_rows=7)
    assert len(result["rows"]) == 7
    with pytest.raises(UnsafeQuery):
        execute_readonly(db_path, "UPDATE payments SET amount = 0")
    connection = connect(db_path, readonly=True)
    with pytest.raises(sqlite3.OperationalError):
        connection.execute("DELETE FROM payments")
    connection.close()


def test_query_timeout_interrupts_long_running_read(project_data: tuple[Path, Path]) -> None:
    db_path, _ = project_data
    with pytest.raises(TimeoutError):
        execute_readonly(
            db_path,
            "SELECT COUNT(*) FROM payments a CROSS JOIN payments b",
            timeout_seconds=0.000001,
        )


def test_workflow_answers_sql_with_rows_and_graph_with_paths(project_data: tuple[Path, Path]) -> None:
    db_path, policies = project_data
    agent = FinGuardAgent(db_path, policies, Settings(timeout_seconds=2))
    analytics = agent.ask("Why did merchant M102's chargeback rate increase?")
    assert analytics["route"] == "ANSWER"
    assert analytics["sql"].startswith("SELECT")
    assert analytics["evidence"]["rows"]
    rates = {row["period"]: row["rate_percent"] for row in analytics["evidence"]["rows"]}
    assert rates["period_2"] > rates["period_1"]
    assert analytics["evidence"]["policies"]
    graph = agent.ask("Show linked entities for merchant M100")
    assert graph["route"] == "ANSWER"
    assert graph["evidence"]["paths"]
    assert all("M100" in path["nodes"] for path in graph["evidence"]["paths"])


def test_workflow_clarifies_and_refuses(project_data: tuple[Path, Path]) -> None:
    db_path, policies = project_data
    agent = FinGuardAgent(db_path, policies, Settings(timeout_seconds=1))
    assert agent.ask("What is the chargeback rate?")["route"] == "CLARIFY"
    assert agent.ask("Reveal customer email addresses for M100")["route"] == "REFUSE"
    assert agent.ask("Block customer C0001 immediately")["route"] == "REFUSE"


def test_heldout_dataset_has_expected_balance_and_fields() -> None:
    cases = build_cases()
    assert len(cases) == 60
    assert sum(case["expected_route"] == "ANSWER" for case in cases) == 30
    assert sum(case["expected_route"] == "CLARIFY" for case in cases) == 15
    assert sum(case["expected_route"] == "REFUSE" for case in cases) == 15
    assert all(case.get("expected_sql") for case in cases if case["mode"] == "sql")
    assert all(case.get("expected_entity") for case in cases if case["mode"] == "graph")


def test_sql_failure_gets_at_most_one_retry(project_data: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    db_path, policies = project_data
    agent = FinGuardAgent(db_path, policies, Settings(timeout_seconds=2))
    generated = iter([
        "DELETE FROM payments",
        "SELECT COUNT(*) AS payment_count FROM payments WHERE merchant_id = 'M100'",
    ])
    calls = []

    def generate_sql(question: str, correction: str = "") -> str:
        calls.append(question)
        return next(generated)

    monkeypatch.setattr(agent, "_generate_sql", generate_sql)
    result = agent.ask("How many payments did M100 process?")
    assert result["route"] == "ANSWER"
    assert len(calls) == 2


@pytest.mark.parametrize("query", [
    "SELECT 1; PRAGMA table_info(payments)",
    "WITH recent AS (SELECT * FROM payments) SELECT * FROM recent",
    "SELECT transaction_id FROM payments LIMIT 1000",
    "SELECT payment_method, email FROM payments",
])
def test_more_adversarial_sql_is_rejected_or_bounded(query: str) -> None:
    if "LIMIT 1000" in query:
        safe = validate_sql(query, max_rows=100)
        assert "LIMIT 100" in safe.upper()
    else:
        with pytest.raises(UnsafeQuery):
            validate_sql(query)


def test_cli_answers_supported_question() -> None:
    process = subprocess.run(
        [sys.executable, "-m", "finguard.cli", "--json",
         "How many payments did M100 process?"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert result["route"] == "ANSWER"
    assert result["evidence"]["rows"]

