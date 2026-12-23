# FinGuard AI

A research-oriented financial intelligence agent built with Python, LangGraph, SQLite, NetworkX, SQLGlot, and Streamlit. The project is a portfolio/demo MVP using reproducible synthetic transactions; it is not a production fraud system.

## What works

- Deterministic synthetic merchants, customers, devices, payments, refunds, and chargebacks (`seed=20261223` by default). M102 has a deliberately elevated late-period chargeback rate.
- A transaction knowledge graph with customer, merchant, transaction, and device edges; graph results return paths and matched risk-policy citations.
- A LangGraph workflow with `ANSWER`, `CLARIFY`, and `REFUSE` outcomes. Common local analytics use explicit SQL templates; other supported SQL can use an optional model.
- SQLGlot validation, SQLite read-only mode and authorizer, a progress-handler timeout, bounded result rows, sensitive-column restrictions, and at most one SQL correction attempt.
- Streamlit chat demo, synthetic-data summary, 60-case evaluation fixture, and pytest checks.
- Optional Ollama or other OpenAI-compatible chat-completions endpoint. No API key or paid service is required for the deterministic MVP.

## Quick start (Windows PowerShell)

```powershell
cd .\FinGuard-AI
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m finguard.seed_data --db data/finguard.sqlite --seed 20261223 --payments 800
python -m streamlit run finguard/app.py
```

Alternatively, install the package and use the command-line entry point:

```powershell
python -m pip install -e .
finguard "How many payments did M100 process?"
finguard --json "Why did merchant M102's chargeback rate increase?"
```

Run automated tests:

```powershell
python -m pytest -q
```

## Public CLI

After installing with `python -m pip install -e .`, run:

```powershell
finguard "How many payments did M100 process?"
finguard "Show linked entities for merchant M102"
finguard --json "Why did merchant M102's chargeback rate increase?"
```

The Streamlit app creates the demo database on first launch if needed. Example questions:

- “Why did merchant M102's chargeback rate increase?”
- “Show linked entities for merchant M102”
- “How many payments did M100 process?”

Without a model, deterministic question patterns work locally; model-dependent requests return an explicit safe clarification/error instead of invented evidence.

## Optional model configuration

For local Ollama, start Ollama and pull a model such as `qwen2.5:3b`, then set:

```powershell
$env:FINGUARD_PROVIDER = "ollama"
$env:FINGUARD_MODEL = "qwen2.5:3b"
$env:FINGUARD_BASE_URL = "http://localhost:11434/v1"
```

For a compatible hosted or self-hosted endpoint, set `FINGUARD_BASE_URL`, `FINGUARD_MODEL`, and `FINGUARD_API_KEY`. The app also exposes these settings in its sidebar. Never put API keys in source control.

## Evaluation

`evaluation/cases.jsonl` contains 60 fixed, hand-authored cases: 15 SQL analytics, 15 graph-path questions (including multi-hop links), 15 ambiguous questions, and 15 unsupported/adversarial requests. Reference SQL is executed against the same seeded database; graph evidence must include the expected entity. Run:

```powershell
python -m evaluation.run_eval
```

For the basic direct-model baseline, use `--baseline`; this sends model requests and can incur cost if configured to use a paid API:

```powershell
python -m evaluation.run_eval --baseline
```

The runner reports execution accuracy, clarification recall, refusal recall, evidence accuracy, and mean latency, and saves `evaluation/results.json` for the Streamlit dashboard. The default run is deterministic and does not use a model. The raw-model baseline uses the same configured model as the agent and is intentionally not run automatically. This environment has no local Ollama endpoint, so no LLM baseline-versus-agent comparison is claimed; run both commands against the same available model before making model-quality claims. Token/cost data is not recorded because common OpenAI-compatible services do not return comparable usage/cost fields. A FINCH subset is not bundled or evaluated; add it only as a separate, license- and schema-checked extension.

## Docker

```powershell
docker build -t finguard-ai .
docker run --rm -p 8501:8501 -v ${PWD}/data:/app/data finguard-ai
```

## Architecture

```mermaid
flowchart TD
    U[Question + conversation] --> L[LangGraph route]
    L -->|analytics| T[SQL template or configured model]
    T --> V[SQLGlot validation]
    V --> R[SQLite read-only authorizer + timeout + row cap]
    R --> E[SQL + source rows]
    L -->|relationships| G[NetworkX graph retrieval]
    G --> P[Graph paths + policy citations]
    L -->|underspecified| C[Clarification]
    L -->|sensitive or action request| F[Refusal]
    E --> A[Evidence-grounded response]
    P --> A
```

## Safety and limitations

- Data is synthetic. No real user is analyzed, scored, flagged, or blocked. This is decision support and does not automate account actions.
- The database intentionally contains no direct personal identifiers; sensitive field names and wildcard selection are also denied by the SQL validator.
- Model output is untrusted. Generated SQL must pass validation and read-only execution controls; a failed query is corrected at most once.
- SQL validation uses an allowlist and intentionally rejects CTEs, subqueries, unions, and wildcard projection. The local templates cover only common demo questions.
- Graph paths show dataset relationships, not causation or proof of fraud. Policy matching is simple lexical retrieval rather than a production policy engine.
- The fixed date split in the M102 sample explanation is tied to the default generated dataset. Changing the generator's dates requires updating that example and its reference cases.
- The case set is manually authored but small and synthetic; it is not a statistically representative financial-risk benchmark. This MVP does not claim production readiness, model quality, or deployment.

