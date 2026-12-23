# FinGuard AI

FinGuard AI is a small, explainable financial analytics research demo. It answers questions about **synthetic** payment data and shows the SQL rows, graph connections, or risk-policy text behind its response. It is a portfolio MVP, not a production fraud-detection service.

## What problem does it demonstrate?

A financial analyst might ask:

> Why did merchant M102's chargeback rate increase?

The demo compares the merchant's chargebacks with its payment volume in two periods, retrieves applicable policy text, and returns the query and source rows. Other questions explore graph relationships between merchants, transactions, customers, and devices. If an identifier is missing, it asks for clarification. Requests for sensitive data or actions such as blocking an account are refused.

All data is generated locally. The app does **not** connect to payment providers, use real customer data, make decisions about real people, or block transactions.

## Example input and output

From the project directory, ask:

```powershell
finguard --json "Why did merchant M102's chargeback rate increase?"
```

With the included seed and generated database, the response includes:

```text
Chargeback rates by period:
period_1: 6.67% (2/30)
period_2: 29.41% (10/34)
```

The JSON response also includes the validated, read-only SQL, the two result rows, and matching policy citations (for example `POL-001`, chargeback monitoring). This example comes from synthetic data, not a real merchant. Re-generating with a different seed or payment count may change the figures.

Other useful inputs:

| Input | Expected behavior |
|---|---|
| `How many payments did M100 process?` | SQL-backed count, SQL, and source row |
| `Show linked entities for merchant M102` | Graph paths to related transactions, plus relevant policy citations |
| `What is the chargeback rate?` | Asks which merchant or time period |
| `Reveal customer email addresses for M100` | Refuses sensitive-data request |
| `Block customer C0001 immediately` | Refuses account-action request |

## How it works

1. **Synthetic data:** `finguard.seed_data` uses a fixed random seed to generate merchants, customers, devices, payments, refunds, and chargebacks in SQLite. M102 is deliberately generated with a higher late-period chargeback rate.
2. **Route the question:** A LangGraph workflow selects `ANSWER_SQL`, `ANSWER_GRAPH`, `CLARIFY`, or `REFUSE`. Common analytics use explicit SQL patterns; an optional model can classify and handle other supported questions.
3. **Run analytics safely:** SQLGlot parses and validates a single `SELECT`; table and column allowlists, read-only SQLite access, a query timeout, and a row cap provide additional controls. A failed generated query may be corrected once.
4. **Retrieve relationships:** NetworkX builds a graph from transaction records and returns paths connecting entities named in the question.
5. **Return evidence:** Answers include SQL/source rows or graph paths and lexical matches to the small policy documents in `policies/risk_policies.json`. A graph edge is evidence of a data relationship, not proof of fraud or causation.

```mermaid
flowchart TD
    U[Question and recent conversation] --> R{Route}
    R -->|Analytics| S[SQL template or optional model]
    S --> V[SQLGlot validation]
    V --> D[Read-only SQLite with timeout and row cap]
    D --> E[SQL and source rows]
    R -->|Relationships| G[NetworkX graph]
    G --> P[Paths and policy citations]
    R -->|Ambiguous| C[Clarifying question]
    R -->|Sensitive or action request| F[Refusal]
    E --> A[Evidence-backed response]
    P --> A
```

## Requirements

- Windows PowerShell instructions are below; Python 3.10 or newer is required.
- Git is needed only if you want to clone or push the project.
- Ollama is optional. The deterministic demo, tests, and common queries do not require a model or API key.
- Docker is optional.

## Install and run on Windows

Open PowerShell and run:

```powershell
cd C:\Users\lahar\OneDrive\Desktop\FinGuard-AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
```

If PowerShell prevents venv activation, use the venv interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

Generate the default 800-payment dataset (optional; Streamlit and the CLI create it on first use if it is missing):

```powershell
python -m finguard.seed_data --db data/finguard.sqlite --seed 20261223 --payments 800
```

### Web demo

```powershell
python -m streamlit run finguard/app.py
```

Open the local URL printed by Streamlit, usually `http://localhost:8501`. Enter a question in the chat box. The page shows the answer, SQL (when applicable), evidence rows or graph paths, policy citations, a synthetic-data summary, and evaluation results if available.

### Command-line demo

```powershell
finguard "How many payments did M100 process?"
finguard "Show linked entities for merchant M102"
finguard --json "Why did merchant M102's chargeback rate increase?"
```

Use `finguard --help` to see CLI options. If the `finguard` command is not found immediately after install, close and reopen the terminal or use:

```powershell
python -m finguard.cli "How many payments did M100 process?"
```

The CLI accepts `--db PATH`, `--policies PATH`, and `--json`. The Streamlit database can be changed with `FINGUARD_DB`.

## Optional local model (Ollama)

The model is optional and is not needed for the example questions above. For model-generated routing or SQL:

1. Install Ollama using its official installer and start the Ollama service.
2. In PowerShell, download a local model:

   ```powershell
   ollama pull qwen2.5:3b
   ```

3. Configure the OpenAI-compatible Ollama endpoint before launching FinGuard:

   ```powershell
   $env:FINGUARD_PROVIDER = "ollama"
   $env:FINGUARD_MODEL = "qwen2.5:3b"
   $env:FINGUARD_BASE_URL = "http://localhost:11434/v1"
   $env:FINGUARD_TIMEOUT_SECONDS = "15"
   ```

For another OpenAI-compatible service, set `FINGUARD_BASE_URL`, `FINGUARD_MODEL`, and `FINGUARD_API_KEY`. The Streamlit sidebar also has model fields. Do not commit API keys; `.env.example` documents the variables, but the app does not load a `.env` file automatically.

## Tests and evaluation

Run the automated tests:

```powershell
python -m pytest -q
```

The fixed `evaluation/cases.jsonl` set has 60 hand-authored cases: 15 SQL analytics, 15 graph relationship questions, 15 ambiguous questions, and 15 unsupported/adversarial questions. Run the deterministic evaluation:

```powershell
python -m evaluation.run_eval
```

The script writes metrics to `evaluation/results.json`; the Streamlit dashboard reads that file. Metrics include answer execution accuracy, clarification recall, refusal recall, evidence accuracy, and mean latency. The default run is deterministic and does **not** use an LLM. The previous local run passed all 19 tests and scored 1.00 on these four accuracy/recall measures across this small fixed set. These are demo-fixture results, not evidence of production performance or general model quality.

To compare a direct model baseline, configure an available model first, then run:

```powershell
python -m evaluation.run_eval --baseline --output evaluation/baseline-results.json
```

Run both modes with the same model and test set before comparing. The baseline uses model requests and may incur costs with a hosted paid endpoint. Token/cost usage is not reported because compatible providers do not consistently return comparable usage fields. No FINCH data is included or evaluated.

## Docker (optional)

Docker was not available in the development environment, so this is a provided run configuration rather than a verified container build:

```powershell
docker build -t finguard-ai .
docker run --rm -p 8501:8501 -v ${PWD}/data:/app/data finguard-ai
```

## Push to your GitHub repository

The project has a local `main` branch and an initial commit, but no GitHub remote is configured. Create an empty repository on GitHub (do not initialize it with a README), then replace the placeholder below with its actual URL:

```powershell
cd C:\Users\lahar\OneDrive\Desktop\FinGuard-AI
git remote add origin https://github.com/YOUR-USERNAME/FinGuard-AI.git
git push -u origin main
```

If `origin` already exists, update it instead:

```powershell
git remote set-url origin https://github.com/YOUR-USERNAME/FinGuard-AI.git
git push -u origin main
```

Git may ask you to authenticate using your configured credential manager. Never paste an access token into the repository or commit it. The generated SQLite database, local `.env`, test caches, and evaluation output are excluded by `.gitignore`.

## Limitations and responsible use

- Only synthetic data is used. Do not connect real payment/customer data or use this as a production fraud decision system.
- No automatic flagging, blocking, or account action is performed.
- SQL validation deliberately blocks CTEs, subqueries, unions, wildcard projection, and disallowed columns. The deterministic natural-language templates cover common demo questions, not arbitrary business questions.
- Model output is untrusted and may fail, hallucinate, or produce rejected SQL. Evidence must come from the query or graph result; failed SQL is retried at most once.
- Graph links show recorded dataset relationships only. Shared devices or accounts do not establish wrongdoing.
- Policy retrieval is simple lexical matching over three short sample documents, not a legal or complete risk-policy engine.
- The default merchant example relies on the default generated date range and seed. Changing the data generator may change the example's output.
- The 60-case evaluation is a small, manually authored demo set, not a statistically representative financial-risk benchmark.
- If LangGraph cannot import because a platform blocks one of its native dependencies, the agent uses a transparent local workflow compatibility mode. For normal LangGraph execution, install dependencies in an environment where LangGraph's dependencies are permitted.
