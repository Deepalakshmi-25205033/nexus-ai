# NEXUS AI – Autonomous Incident Intelligence & Human-Gated Remediation Agent (Level 2)
## Project Links

- GitHub: https://github.com/Deepalakshmi-25205033/nexus-ai
- Live Demo: https://nexus-ai-jagd.vercel.app

> **SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA.** Every asset, log, metric, person, and event in this
> project is fictional and labelled synthetic.

NEXUS AI takes an abnormal operational signal (for example "scan failure rate jumped on scanner SCAN-14"),
investigates the surrounding logs, events, metrics, change records, maintenance windows, and dependency
topology **read-only**, and produces an evidence-backed diagnosis: incident vs false alarm, severity, failure
domain, root cause, causal chain, confidence with explanation, and a timeline. Reports can be downloaded as
JSON and as a human-readable Markdown/text document, and every case is stored in SQLite.

## Level 1 features

| Feature | Where |
|---|---|
| Streamlit dashboard (Investigate / Case history / How it works) | `app.py`, `.streamlit/config.toml` |
| Abnormal signal input (synthetic presets or manual entry, validated) | `app.py`, `nexus/agent.py` (`_intake`) |
| Incident vs false alarm vs inconclusive detection | `nexus/reasoning.py` (`diagnose`) |
| Severity classification (critical/high/medium/low/none, with explanation) | `nexus/reasoning.py` (`_severity`) |
| Failure domain classification (equipment, sensing, application, data_store, network, …) | asset domain of the diagnosed root-cause asset |
| Synthetic log and event investigation | `nexus/db.py` (`EvidenceRepository.collect`), `nexus/seed.py` |
| Reusable agent-based investigation workflow | `nexus/agent.py` (`InvestigationAgent`, 8 traced steps) |
| Root cause diagnosis from 6 generic hypotheses | `nexus/reasoning.py` |
| Evidence-backed causal chain (every link cites retrieved evidence ids) | `nexus/reasoning.py`, report `causal_chain` |
| Confidence score with explanation | `nexus/reasoning.py` (`_confidence`), adjusted by AI review |
| Incident timeline | `nexus/report.py` (`build_timeline`) |
| JSON report download | dashboard "Download JSON report" |
| Human-readable report download (.md and .txt) | `nexus/report.py` (`report_to_markdown`) |
| SQLite storage (evidence + `investigation_cases` case log) | `nexus/db.py` (`CaseLog`) |
| Sensitive data masking (secrets, emails, phones, names) | `nexus/masking.py` |
| Strict read-only investigation | `nexus/db.py` (mode=ro + SQL authorizer + SELECT-only guard) |
| Gemini review when configured, local evidence engine fallback | `nexus/gemini.py` |

## Technologies

| Technology | Purpose |
|---|---|
| Python 3.10+ (tested on 3.13) | Application language |
| Streamlit | Interactive dashboard UI |
| pandas | Evidence, timeline, and case-history tables |
| SQLite (`sqlite3`) | Synthetic evidence store (opened `mode=ro`) and case-file storage |
| Google Gemini (`google-genai`) | Optional AI analyst review of masked evidence |
| python-dotenv | Loads configuration from `.env` |
| pytest + Streamlit `AppTest` | Automated tests for the engine, safety guarantees, and dashboard |

## How the investigation works

`InvestigationAgent.investigate(signal)` runs these steps and records each one in the report trace:

1. **Signal intake** – validates asset, metric, numeric values, and the ISO-8601 UTC timestamp; masks the description.
2. **Evidence collection (read-only)** – collects records for the signal asset, its non-site parents, and up to two
   upstream dependency hops, within −90/+5 minutes of the signal (change records: −6 hours).
3. **Sensitive data masking** – redacts secrets, emails, phone numbers, and personal names before anything is
   reasoned over, displayed, stored, or sent to a model.
4. **Anomaly check** – measures the deviation from the supplied baseline.
5. **Hypothesis scoring** – scores planned maintenance, telemetry nuisance, resource exhaustion, upstream dependency,
   recent change, and local component fault **only from retrieved records**. If none reaches its support threshold
   the verdict is *inconclusive*. There is no scenario catalogue; the preset id is never passed to the reasoner,
   and changing the evidence changes the answer (see `tests/test_agent.py`).
6. **AI analyst review** – if `GEMINI_API_KEY` is set, Gemini receives the masked evidence and the engine result
   and returns a narrative. The narrative is accepted only if every evidence id it cites was actually retrieved;
   otherwise (or on any API error) the local engine result stands. A Gemini disagreement lowers confidence by 0.10.
7. **Report assembly** – verdict, severity, failure domain, root cause, causal chain, ruled-out hypotheses,
   confidence explanation, timeline, masking summary, and limitations.
8. **Case storage** – inserts the report into `investigation_cases`. Evidence tables are never modified.

### Read-only guarantees

- Evidence is opened with SQLite URI `mode=ro`.
- A SQLite authorizer denies every action except reads.
- `EvidenceRepository.execute_read` rejects non-SELECT and multi-statement SQL.
- `CaseLog` can only `INSERT INTO investigation_cases` (and read it back); it refuses anything that names an evidence table.

## Project layout

```
app.py                  Streamlit dashboard
asgi.py                 ASGI entry point for Vercel / uvicorn (serves app.py)
nexus/agent.py          Reusable investigation workflow (agent steps + trace)
nexus/reasoning.py      Generic hypothesis scoring, severity, confidence
nexus/db.py             Read-only evidence repository and case log
nexus/gemini.py         Optional Gemini review with evidence-id validation
nexus/report.py         Timeline and human-readable report rendering
nexus/masking.py        Secret / PII masking
nexus/seed.py           Synthetic demo database builder
nexus/config.py         Settings from .env
tests/                  Pytest suite (engine, read-only, masking, Gemini fallback, dashboard)
data/                   SQLite database location (created automatically)
```

## Configuration

Copy `.env.example` to `.env` (only if you do not already have one) and optionally add your key:

```
GEMINI_API_KEY=            # leave empty to use the local evidence-based engine
GEMINI_MODEL=gemini-3.5-flash-lite
NEXUS_DB_PATH=data/nexus_synthetic.db
```

`.env` is git-ignored. The key is never displayed, logged, or written to reports.

## Setup and run on Windows (PowerShell)

```powershell
git clone https://github.com/Deepalakshmi-25205033/nexus-ai.git
cd nexus-ai
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env   # only if you do not already have a .env; then add your Gemini key (optional)
python -m nexus.seed          # optional: (re)build the synthetic database; the app also creates it if missing
streamlit run app.py
```

Open http://localhost:8501. If PowerShell blocks activation, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use Command Prompt with `.venv\Scripts\activate.bat`.

Run the tests:

```powershell
python -m pytest -v
```

## Deploy on Vercel

The dashboard runs on Vercel's Python runtime as an ASGI application. No separate frontend exists:
Streamlit serves its own UI and talks to the Python process over a WebSocket (`/_stcore/stream`).

| File | Role |
|---|---|
| `asgi.py` | Entry point. `app = st.App("app.py")` is Streamlit's official ASGI app and runs the unchanged `app.py` dashboard |
| `pyproject.toml` | Dependencies plus `[tool.vercel] entrypoint = "asgi:app"` |
| `vercel.json` | `"framework": "python"` so Vercel builds a Python function instead of a static site |
| `.python-version` | Pins Python 3.12 |

Steps:

1. In Vercel, import `Deepalakshmi-25205033/nexus-ai`.. Leave Framework Preset, Root Directory, and Build/Output commands at their defaults; `vercel.json` sets the framework.
2. In **Settings → Environment Variables** add:
   - `VERCEL_SUPPORT_LARGE_FUNCTIONS` = `1` (Streamlit + pandas + pyarrow is about 400 MB, above the standard function size).
   - `GEMINI_API_KEY` = your key (optional; without it the local evidence engine is used).
   - `GEMINI_MODEL` = `gemini-3.5-flash-lite` (optional).
3. Make sure **Settings → Functions → Fluid Compute** is enabled (default for new projects); WebSockets require it.
4. Redeploy.

On Vercel the synthetic SQLite database is created automatically at `/tmp/nexus_synthetic.db`, because the
deployment filesystem is read-only. `/tmp` is per instance and temporary, so case history resets when an
instance is recycled, and a WebSocket session ends at the function's maximum duration (300 s on Hobby);
the page reconnects and you re-run the investigation. Use a persistent host (e.g. Streamlit Community
Cloud, Render, or a VM) if you need durable case history.

Production-style local run of the same ASGI entry point:

```powershell
uvicorn asgi:app --port 8501
```

## Demo signals (synthetic)

| Preset | Asset / metric | What the evidence engine finds |
|---|---|---|
| SYN-SIG-POOL | SCAN-14 `scan_failure_rate` | Incident, high, data_store – DB-01 connection pool exhaustion propagating via WMS-API |
| SYN-SIG-MAINT | CONV-12 `throughput_packages` | False alarm – inside a planned maintenance window |
| SYN-SIG-SENSOR | TEMP-07 `dock_temperature_c` | False alarm – stuck sensor while dock throughput stays normal |
| SYN-SIG-DEPLOY | WMS-API `api_error_rate` | Incident, high, application – errors follow a recent deploy |
| SYN-SIG-WEAK | EDGE-NET `packet_loss_ratio` | Inconclusive – not enough evidence for any hypothesis |

These outcomes are produced by the generic scoring rules from the stored records; they are not hard-coded.
You can also enter a manual signal for any asset and time.

## Limitations

- Synthetic data only; the evidence window and dependency scope are fixed.
- Confidence is capped at 0.92 because records outside the retrieved window are not examined.
- Gemini output is advisory: it can lower confidence and add a narrative, but cannot introduce evidence.

## Level 2: response planning

After an investigation, the dashboard shows recommendations, rule-based risk, impact, validation, rollback and a human approval record, with Markdown, JSON and PDF downloads. Planning is deterministic and advisory; nothing is executed.

## Synthetic scenarios added for Level 2

SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA

Database connection failure uses `SYN-SIG-POOL`. The other required scenarios are `SYN-SIG-INGEST` (ingestion delay), `SYN-SIG-LATENCY` (API latency), `SYN-SIG-STORAGE` (cloud storage access), `SYN-SIG-MEMORY` (high memory), `SYN-SIG-ETL` (ETL job failure) and `SYN-SIG-DEPEND` (service dependency). Existing databases gain them at startup.

## Dashboard pages and reports

Pick a page in the sidebar. Run a case in the Investigation Workspace, then choose it on any other page. Each page downloads its own Markdown, JSON and PDF report; Reports and Exports includes the complete approval package. Gemini recommendations need `GEMINI_API_KEY` and are rejected unless every item cites retrieved evidence. The risk matrix is a rule-based rating, not a measured probability.

## Persistence, approval and risk rules

Level 2 tables are added at startup without altering Level 1 data. Approval is refused unless all four checklist items are recorded; decisions and audit entries are append-only. Reviewer names are self-declared, not authenticated. Risk = disruption + data + uncertainty + severity (High >= 9, Medium >= 6, else Low; UNKNOWN without supporting evidence). PDFs use DejaVu Sans when installed (`packages.txt` installs it on Streamlit Community Cloud) or the font in `NEXUS_PDF_FONT`.
## One-Command Setup and Startup

Prerequisites: Python 3.10+ and Git.

Clone the repository:

```bash
git clone https://github.com/Deepalakshmi-25205033/nexus-ai.git
cd nexus-ai
```

Install dependencies and launch the application:

```bash
python setup.py
```

The setup script automatically creates a virtual
environment, installs dependencies and starts NEXUS AI.
The application initializes its synthetic database.

Open http://localhost:8501.

A Gemini API key is optional. Without a key,
the local evidence-based engine is used.

No production infrastructure is modified.
