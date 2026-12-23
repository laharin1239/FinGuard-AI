from __future__ import annotations

from pathlib import Path

from finguard.config import Settings
from finguard.seed_data import generate
from finguard.workflow import FinGuardAgent


def test_followup_uses_single_unambiguous_entity_from_history(tmp_path: Path) -> None:
    db_path = tmp_path / "context.sqlite"
    generate(db_path, payment_count=120)
    agent = FinGuardAgent(db_path, Path(__file__).parents[1] / "policies" / "risk_policies.json", Settings())
    result = agent.ask(
        "And how many chargebacks?",
        [{"role": "user", "content": "How many payments did M100 process?"}],
    )
    assert result["route"] == "ANSWER"
    assert result["evidence"]["rows"][0]["chargeback_count"] >= 0

