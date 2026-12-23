from __future__ import annotations

import argparse
import json
from pathlib import Path

from finguard.config import Settings
from finguard.seed_data import generate
from finguard.workflow import FinGuardAgent


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="FinGuard AI evidence-grounded demo")
    parser.add_argument("question", nargs="*", help="Question to investigate")
    parser.add_argument("--db", type=Path, default=project_root / "data" / "finguard.sqlite")
    parser.add_argument("--policies", type=Path, default=project_root / "policies" / "risk_policies.json")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Print the full result as JSON")
    args = parser.parse_args()

    if not args.question:
        parser.print_help()
        return
    if not args.db.exists():
        generate(args.db)

    agent = FinGuardAgent(args.db, args.policies, Settings.from_env())
    result = agent.ask(" ".join(args.question))
    if args.json_output:
        print(json.dumps(result, indent=2, default=str))
        return
    print(result["answer"])
    if result.get("sql"):
        print("\nSQL:")
        print(result["sql"])
    evidence = result.get("evidence", {})
    if evidence.get("rows"):
        print("\nSource rows:")
        print(json.dumps(evidence["rows"], indent=2))
    if evidence.get("paths"):
        print("\nGraph paths:")
        print(json.dumps(evidence["paths"], indent=2))
    if evidence.get("policies"):
        print("\nPolicy sources:")
        for policy in evidence["policies"]:
            print(f"- {policy['id']} — {policy['title']}: {policy['text']}")
    if result.get("error"):
        print(f"\nDetails: {result['error']}")


if __name__ == "__main__":
    main()
