# NEXUS AI — Intelligent Incident Detection, Root Cause Diagnosis & Response Planning Agent

[![Python](https://img.shields.io/badge/Python-3.10%2B%20(tested%203.13)-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![SQLite](https://img.shields.io/badge/SQLite-Read--Only%20Evidence%20%2B%20Audit%20Log-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Gemini](https://img.shields.io/badge/Google%20Gemini-Advisory%20Review-4285F4?logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Deployment](https://img.shields.io/badge/Live%20Demo-Vercel%20ASGI-000000?logo=vercel&logoColor=white)](https://nexus-ai-jagd.vercel.app/)
[![License](https://img.shields.io/badge/Repository-nexus--ai-181717?logo=github)](https://github.com/Deepalakshmi-25205033/nexus-ai)

> **Evidence-First Operational Intelligence:** Read-only incident investigation, deterministic causal diagnosis, PII/secret masking, and human-in-the-loop response planning.

---

## 1. Project Title and Professional Tagline

**NEXUS AI** — *Intelligent Incident Detection, Root Cause Diagnosis, and Advisory Response Planning Agent*

---

## 2. Project Overview

NEXUS AI is a Python/Streamlit operational intelligence application designed to investigate abnormal telemetry signals, isolate root causes across dependent infrastructure, and generate structured, audit-ready incident and response reports. Rather than relying on unconstrained generative guesses, NEXUS AI enforces **read-only evidence retrieval**, **sensitive-data masking**, **hypothesis scoring**, and **evidence-validated AI review**, followed by **Level 2 advisory response planning** with append-only human approval records.

- **Repository:** `https://github.com/Deepalakshmi-25205033/nexus-ai`
- **Live Deployment:** `https://nexus-ai-jagd.vercel.app/` (Vercel Python ASGI runtime serving `asgi:app` -> `app.py`)

---

## 3. Problem Statement

Modern operations teams face high alert fatigue, fragmented logs, and cascading dependency failures:

- Alerts frequently fire during **planned maintenance** or **stuck/noisy sensors**, wasting engineering hours on false alarms.
- Manual cross-referencing of metrics, events, change records, and upstream dependencies is slow under incident pressure.
- Uncontrolled LLM troubleshooting can **hallucinate root causes**, cite non-existent evidence, or leak secrets/PII into external prompts and exports.
- Incident response plans often lack standardized risk ratings, rollback steps, validation checklists, and immutable approval trails.

---

## 4. Proposed Solution

NEXUS AI implements a two-stage, guardrailed operational workflow:

1. **Level 1 — Evidence-Backed Diagnosis (`InvestigationAgent`):** Validates and masks incoming signals, queries SQLite evidence strictly in read-only mode (`mode=ro` + SQLite authorizer + `SELECT`-only guard), scores generic failure hypotheses from retrieved records, optionally runs an evidence-validated Google Gemini review, and records an 8-step execution trace.
2. **Level 2 — Advisory Response Planning & Approval:** Generates deterministic recommendations, rule-based risk ratings, impact/validation/rollback plans, and append-only human approval packages (Markdown, JSON, and PDF), without executing automated remediation against live systems.

---

## 5. Project Objectives

- Deliver reproducible **incident vs. false alarm vs. inconclusive** classification with severity, failure domain, causal chains, and confidence explanations.
- Guarantee **zero mutation** of evidence tables during investigation via database-level and query-level read-only enforcement.
- Redact secrets, emails, phone numbers, and personal names **before** reasoning, UI rendering, persistence, or model calls.
- Keep Gemini strictly **advisory**—rejecting any AI narrative/recommendation that cites unretrieved evidence IDs.
- Enforce **human-in-the-loop governance** (4-item approval checklist and append-only audit trail) and multi-format exportable reporting.

---

## 6. Key Features

- **Multi-Page Streamlit Dashboard:** Investigation Workspace, Case History, How It Works, Level 2 Response Planning, and Reports & Exports.
- **Validated Signal Intake:** Synthetic presets (`SYN-SIG-POOL`, `SYN-SIG-MAINT`, `SYN-SIG-SENSOR`, `SYN-SIG-DEPLOY`, `SYN-SIG-WEAK`, plus Level 2 scenarios) or manual asset/metric/ISO-8601 UTC timestamp entry.
- **8-Step Traced Investigation Pipeline:** Intake, read-only evidence collection, masking, anomaly check, hypothesis scoring, optional Gemini review, report assembly, and case storage.
- **Causal Chain & Timeline Builder:** Every causal link cites retrieved evidence IDs; ruled-out hypotheses and confidence caps are explicitly reported.
- **Sensitive Data Masking (`nexus/masking.py`):** Redacts secrets, emails, phone numbers, and personal names.
- **Defense-in-Depth Read-Only Guarantees:** SQLite URI `mode=ro`, SQLite authorizer blocking writes, `SELECT`-only/single-statement guard, and `CaseLog` write isolation.
- **Level 2 Response & Approval Workflow:** Deterministic recommendations, risk matrix (`High >= 9`, `Medium >= 6`, else `Low`, or `UNKNOWN` without supporting evidence), validation/rollback plans, and append-only audit logs.
- **Exports:** JSON, Markdown (`.md`), plain text (`.txt`), and PDF (with `DejaVu Sans` / `NEXUS_PDF_FONT` support where configured).

---

## 7. Unique Selling Points (USP)

- **No Scenario Catalogue / No Preset Leakage:** Preset IDs are not passed to the reasoner; verdicts emerge from hypothesis scoring over retrieved evidence.
- **Cryptographically/ID-Checked AI Grounding:** Gemini narratives and Level 2 recommendations are discarded if any cited evidence ID was not actually retrieved.
- **Hardened Read-Only Evidence Layer:** Enforced at the SQLite URI, authorizer callback, and repository query-guard layers.
- **Honest Epistemic Boundaries:** Confidence is capped at `0.92` due to fixed retrieval windows, and Level 2 planning is strictly advisory (no auto-execution).

---

## 8. System Architecture

- **Presentation / Entrypoints:** `app.py` (Streamlit UI), `asgi.py` (`st.App("app.py")` for Vercel/Uvicorn), `.streamlit/config.toml`, `vercel.json`, `pyproject.toml`.
- **Core Agent & Reasoning:** `nexus/agent.py` (`InvestigationAgent`), `nexus/reasoning.py` (hypothesis scoring, severity, confidence), `nexus/masking.py` (PII/secret redaction).
- **AI Review Adapter:** `nexus/gemini.py` (optional `google-genai` review with strict evidence-ID verification and disagreement confidence penalty of `-0.10`).
- **Persistence & Reporting:** `nexus/db.py` (`EvidenceRepository` read-only, `CaseLog`, Level 2 tables/approval audit), `nexus/report.py` (timelines, Markdown/text/PDF rendering), `nexus/seed.py` (synthetic DB builder), `nexus/config.py` (`.env` loader).
- **Research Dataset Store:** `datasets/` (NAB public dataset assets kept separate from the synthetic investigation engine).

---

## 9. Workflow Diagram (Mermaid)

```mermaid
flowchart TD
    A[Signal Input: Preset or Manual UTC] --> B[1. Intake & Validation]
    B --> C[2. Read-Only Evidence Collection\nmode=ro + Authorizer + SELECT Guard]
    C --> D[3. Sensitive Data Masking\nSecrets, Emails, Phones, Names]
    D --> E[4. Anomaly Check vs Baseline]
    E --> F[5. Generic Hypothesis Scoring\nIncident / False Alarm / Inconclusive]
    F --> G{GEMINI_API_KEY Set?}
    G -- No --> I[7. Report Assembly & Trace]
    G -- Yes --> H[6. Gemini Advisory Review\nVerify Evidence IDs; -0.10 if Disagree]
    H --> I
    I --> J[8. CaseLog Insert: investigation_cases]
    J --> K[Level 2 Response Planning\nRisk Matrix, Rollback, Validation]
    K --> L{4-Item Checklist Complete?}
    L -- Yes --> M[Append-Only Approval & Audit Log]
    M --> N[Exports: JSON, MD, TXT, PDF]
```

---

## 10. Technology Stack

| Layer | Technology | Role in NEXUS AI |
| :--- | :--- | :--- |
| Language | Python 3.10+ (tested on 3.13; pinned 3.12 on Vercel) | Core agent, reasoning, masking, DB, and reporting |
| UI & Serving | Streamlit + ASGI (`asgi.py` / Uvicorn) | Interactive dashboard and WebSocket streaming |
| Data Processing | `pandas` | Evidence, timeline, and case-history tables |
| Storage | SQLite (`sqlite3`) | Read-only evidence store (`mode=ro`), case log, Level 2 tables |
| LLM Integration | Google Gemini (`google-genai`) | Optional advisory review of masked evidence |
| Configuration | `python-dotenv` | Loads environment settings from `.env` |
| Testing | `pytest` + Streamlit `AppTest` | Engine, read-only, masking, fallback, and UI tests |
| Deployment | Vercel Python Runtime | Serverless ASGI deployment (`vercel.json`, `pyproject.toml`) |

---

## 11. Module-wise Explanation

| Module / Path | Responsibility |
| :--- | :--- |
| `app.py` | Multi-page Streamlit dashboard (Investigate, Case history, How it works, Level 2 planning, exports). |
| `asgi.py` | Official Streamlit ASGI wrapper (`st.App("app.py")`) for Vercel and `uvicorn`. |
| `nexus/agent.py` | Orchestrates `InvestigationAgent.investigate(signal)` across 8 traced steps. |
| `nexus/reasoning.py` | Scores 6 generic hypotheses (planned maintenance, telemetry nuisance, resource exhaustion, upstream dependency, recent change, local component fault), severity, and confidence. |
| `nexus/masking.py` | Redacts secrets, emails, phone numbers, and personal names before reasoning, storage, display, or LLM calls. |
| `nexus/db.py` | Enforces read-only `EvidenceRepository`, `CaseLog` write isolation, and Level 2 schema/audit persistence. |
| `nexus/gemini.py` | Calls Gemini when configured; validates cited evidence IDs; falls back cleanly to local engine results. |
| `nexus/report.py` | Builds incident timelines and renders Markdown, text, JSON-compatible structures, and PDF exports. |
| `nexus/seed.py` | Builds/populates the synthetic demo SQLite database and ensures Level 2 scenarios exist. |
| `nexus/config.py` | Reads configuration from environment variables / `.env`. |

---

## 12. Latest Level 1, Level 2, and Level 3 Implementations

- **Level 1 (Implemented):** End-to-end read-only investigation pipeline, masking, causal chains, SQLite case logging, JSON/MD/TXT exports, and synthetic presets (`SYN-SIG-POOL`, `SYN-SIG-MAINT`, `SYN-SIG-SENSOR`, `SYN-SIG-DEPLOY`, `SYN-SIG-WEAK`).
- **Level 2 (Implemented):** Advisory response planning with deterministic recommendations, rule-based risk scoring, validation/rollback plans, PDF export, append-only approval/audit records (4 checklist items required), and expanded synthetic scenarios (`SYN-SIG-INGEST`, `SYN-SIG-LATENCY`, `SYN-SIG-STORAGE`, `SYN-SIG-MEMORY`, `SYN-SIG-ETL`, `SYN-SIG-DEPEND`).
- **Level 3 (Not Yet Implemented / Planned):** Autonomous remediation execution, live production connectors, and direct NAB time-series ingestion into `InvestigationAgent` are **not** part of the current implementation.

---

## 13. AI/ML Integration

- **Role:** Optional, advisory analyst review via `google-genai` (defaulting to local deterministic evidence reasoning when unconfigured or on API failure).
- **Guardrails:**
  - Receives **masked** evidence and the engine's diagnosis.
  - Narrative/recommendations are accepted **only** if every cited evidence ID is present in the retrieved set.
  - Disagreement between Gemini and the local engine reduces confidence by `0.10`.
  - Cannot inject new ground-truth evidence or bypass read-only database controls.

---

## 14. Dataset Sources and Data Classification

| Dataset / Source | Classification | Location / Usage | Notes |
| :--- | :--- | :--- | :--- |
| Synthetic Operational Evidence & Scenarios | **Synthetic Demo Data** (Not real production data) | `nexus/seed.py`, SQLite DB (`data/nexus_synthetic.db` or `/tmp/nexus_synthetic.db`) | Powers Level 1 presets and Level 2 scenarios (`SYN-SIG-POOL`, `SYN-SIG-INGEST`, etc.). |
| Numenta Anomaly Benchmark (NAB) EC2 Request Latency | **Real Public Dataset** | `datasets/nab_ec2_request_latency.csv`, `datasets/nab_labels.json`, `datasets/NAB_LICENSE.txt` | Maintained separately for anomaly research; **not yet wired** into `InvestigationAgent`. |

---

## 15. Project Folder Structure

```text
nexus-ai/
├── .github/workflows/          # CI / automation workflows
├── .streamlit/                 # Streamlit theme/config (config.toml)
├── data/                       # Auto-created SQLite DB path (local)
├── datasets/                   # Public NAB dataset, labels, license, README
├── nexus/                      # Core package (agent, reasoning, db, masking, gemini, report, seed, config)
├── tests/                      # pytest + Streamlit AppTest suite
├── app.py                      # Streamlit dashboard entrypoint
├── asgi.py                     # ASGI entrypoint for Vercel / uvicorn
├── pyproject.toml              # Packaging & Vercel ASGI config
├── vercel.json                 # Python runtime configuration
├── requirements.txt            # Python dependencies
├── packages.txt                # System packages (e.g., DejaVu Sans on supported hosts)
├── .env.example                # Environment variable template
├── AI_USAGE.md                 # AI usage notes
├── MODEL_PROMPT_SEED.md        # Prompt seed documentation
├── NEXUS_AI_Level_2_Design_Document.pdf
├── NX-57CEAA2BA3-approval.json / .pdf
└── reasoning_trace.md
```

---

## 16. Installation and Setup Instructions

### Local (Windows PowerShell)

```powershell
git clone [https://github.com/Deepalakshmi-25205033/nexus-ai.git](https://github.com/Deepalakshmi-25205033/nexus-ai.git)
cd nexus-ai
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -m nexus.seed
streamlit run app.py
```

### ASGI / Production-Style Local Run

```bash
uvicorn asgi:app --port 8501
```

---

## 17. Environment Variable Configuration

Create `.env` from `.env.example` (never commit secrets or real API keys):

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | Optional | Enables Gemini advisory review; empty uses local engine fallback. |
| `GEMINI_MODEL` | Optional | Model identifier (e.g., `gemini-3.5-flash-lite` as documented in repo). |
| `NEXUS_DB_PATH` | Optional | Custom SQLite path (defaults to `data/nexus_synthetic.db` locally; `/tmp` on Vercel). |
| `NEXUS_PDF_FONT` | Optional | Custom font path for PDF exports (falls back to `DejaVu Sans` if available). |
| `VERCEL_SUPPORT_LARGE_FUNCTIONS` | Vercel only | Set to `1` to accommodate Streamlit/pandas/pyarrow bundle size. |

---

## 18. Live Demo Link

- **Deployed Application:** [https://nexus-ai-jagd.vercel.app/](https://nexus-ai-jagd.vercel.app/)
- **Deployment Notes:** Runs on Vercel's serverless Python ASGI runtime with ephemeral `/tmp` storage (case history resets on instance recycling) and WebSocket session limits (e.g., 300 s on Hobby). Use a persistent VM/host for durable case history.

---

## 19. Application Screenshots

Add captured UI screenshots under a `docs/` or `assets/` folder and link them here (exact screen captures were not fetched from the live app during documentation generation):

- `Investigation Workspace` — Signal intake, trace steps, causal chain, and confidence summary.
- `Level 2 Response Planning` — Risk matrix, validation/rollback plan, and 4-item approval gate.
- `Case History & Exports` — Stored investigations and JSON/MD/TXT/PDF downloads.

---

## 20. Testing and Validation

```bash
python -m pytest -v
```

Repository test coverage (`tests/`) targets:

- Evidence-driven hypothesis scoring (verifying evidence changes verdicts rather than preset IDs).
- Read-only enforcement (`mode=ro`, SQLite authorizer, query guards, `CaseLog` isolation).
- PII and secret masking prior to reasoning/storage/LLM review.
- Gemini fallback and evidence-ID rejection behavior.
- Dashboard rendering via Streamlit `AppTest`.

---

## 21. Real-World Applications

- **Warehouse & Logistics Automation:** Diagnosing scanner failure spikes (`SCAN-14`), conveyor maintenance windows (`CONV-12`), or stuck dock sensors (`TEMP-07`).
- **Cloud & API Operations:** Correlating API error/latency regressions with recent deploys or upstream database pool exhaustion.
- **Data Engineering & ETL Governance:** Triaging ingestion delays, ETL job failures, storage access errors, and memory pressure with auditable sign-off.

---

## 22. Future Enhancements

- Integrate the public **NAB** dataset into an evaluation harness / adapter mode for real time-series benchmarking.
- Add authenticated identity/RBAC for reviewers instead of self-declared reviewer names.
- Support configurable retrieval windows and external persistent storage backends for serverless deployments.
- Add automated regression benchmarks comparing local engine vs. Gemini-reviewed narratives.

---

## 23. Team and Credits

- **Author / Maintainer:** `Deepalakshmi-25205033` (`nexus-ai` repository).
- **Public Dataset Credit:** Numenta Anomaly Benchmark (NAB) — see `datasets/NAB_LICENSE.txt` and `datasets/README.md`.
- **Third-Party Notices:** See `THIRD_PARTY_NOTICES.md`.

---

## 24. Conclusion

NEXUS AI demonstrates how hackathon and enterprise AI systems can pair **fast, interactive triage** with **strict engineering guardrails**: read-only evidence access, PII/secret redaction, evidence-checked LLM review, honest confidence limits, and append-only human approval workflows.
