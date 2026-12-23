from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from finguard.config import Settings
from finguard.database import connect
from finguard.seed_data import generate
from finguard.workflow import FinGuardAgent

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("FINGUARD_DB", ROOT / "data" / "finguard.sqlite"))
POLICY_PATH = ROOT / "policies" / "risk_policies.json"

st.set_page_config(page_title="FinGuard AI", page_icon="🛡️", layout="wide")
st.title("FinGuard AI")
st.caption("Research demo · synthetic data · evidence-backed analysis only")

if not DB_PATH.exists():
    generate(DB_PATH)
if "history" not in st.session_state:
    st.session_state.history = []

with st.sidebar:
    st.subheader("Model (optional)")
    provider = st.selectbox("API style", ["ollama", "openai-compatible"])
    model_name = st.text_input("Model", os.getenv("FINGUARD_MODEL", "qwen2.5:3b"))
    base_url = st.text_input(
        "Base URL",
        os.getenv("FINGUARD_BASE_URL", "http://localhost:11434/v1"),
        help="For local Ollama use http://localhost:11434/v1.",
    )
    api_key = st.text_input("API key (optional)", type="password", value=os.getenv("FINGUARD_API_KEY", ""))
    if st.button("Clear conversation"):
        st.session_state.history = []

for turn in st.session_state.history:
    with st.chat_message(turn["role"]):
        st.markdown(turn["content"])

question = st.chat_input("Ask about chargebacks, payments, or linked entities…")
if question:
    st.session_state.history.append({"role": "user", "content": question})
    settings = Settings(
        provider=provider, model=model_name, base_url=base_url,
        api_key=api_key, timeout_seconds=5,
    )
    agent = FinGuardAgent(DB_PATH, POLICY_PATH, settings)
    history = [
        {"role": turn["role"], "content": turn["content"]}
        for turn in st.session_state.history[:-1][-6:]
    ]
    result = agent.ask(question, history)
    response = result.get("answer", "No answer was produced.")
    if result.get("error"):
        response += f"\n\n**Details:** {result['error']}"
    if result.get("model_status"):
        response += f"\n\n_{result['model_status']}_"
    st.session_state.history.append({"role": "assistant", "content": response})
    with st.chat_message("assistant"):
        st.markdown(response)
        if result.get("sql"):
            st.code(result["sql"], language="sql")
        evidence = result.get("evidence", {})
        if evidence.get("rows"):
            st.dataframe(evidence["rows"], use_container_width=True)
        if evidence.get("paths"):
            st.markdown("**Graph paths**")
            st.json(evidence["paths"])
        if evidence.get("policies"):
            st.markdown("**Policy sources**")
            for policy in evidence["policies"]:
                st.markdown(f"- **{policy['id']} — {policy['title']}:** {policy['text']}")

st.divider()
st.subheader("Synthetic data snapshot")
db = connect(DB_PATH, readonly=True)
try:
    summary = {
        "payments": db.execute("SELECT COUNT(*) FROM payments").fetchone()[0],
        "merchants": db.execute("SELECT COUNT(*) FROM merchants").fetchone()[0],
        "chargebacks": db.execute("SELECT COUNT(*) FROM chargebacks").fetchone()[0],
    }
finally:
    db.close()
st.json(summary)
st.caption("No real users are assessed, flagged, or blocked. All evidence is from generated demo data.")

results_path = ROOT / "evaluation" / "results.json"
st.divider()
st.subheader("Evaluation dashboard")
if results_path.exists():
    evaluation = json.loads(results_path.read_text(encoding="utf-8"))
    st.caption(
        f"Mode: {evaluation['mode']} · model used: {evaluation['model_used']} · "
        f"cases: {evaluation['metrics']['cases']}"
    )
    metrics = evaluation["metrics"]
    columns = st.columns(5)
    for column, key, label in zip(
        columns,
        ("execution_accuracy", "clarification_recall", "refusal_recall", "evidence_accuracy", "mean_latency_ms"),
        ("Execution accuracy", "Clarification recall", "Refusal recall", "Evidence accuracy", "Mean latency (ms)"),
    ):
        value = metrics.get(key)
        column.metric(label, f"{value:.3f}" if isinstance(value, float) and key != "mean_latency_ms" else value)
else:
    st.info("No evaluation results saved yet. Run `python -m evaluation.run_eval` to populate this dashboard.")

