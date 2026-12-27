# Model, Prompt and Seed Documentation

## 1. AI Model

- Provider: Google Gemini
- Model: `gemini-3.5-flash-lite`
- Integration: Google GenAI Python SDK
- Configuration: Environment variables
- Fallback: Local evidence-based reasoning engine

## 2. Prompt Design

The AI workflow is designed to:

- Analyze retrieved operational evidence.
- Identify probable root causes.
- Generate evidence-backed recommendations.
- Avoid fabricated evidence.
- Preserve sensitive information masking.
- Communicate uncertainty.
- Prevent autonomous remediation execution.

Prompt implementation is maintained in the `nexus/` source directory.

## 3. Synthetic Data Generation

Synthetic evidence is generated through `nexus/seed.py` and stored in SQLite.

All assets, metrics, logs and incidents are fictional.

Supported scenarios:

- Database connection failure
- Data ingestion delay
- API latency
- Cloud storage access failure
- High memory utilization
- ETL job failure
- Service dependency failure

## 4. Reproducibility

The synthetic database can be generated using:

`python -m nexus.seed`

Automated tests can be executed using:

`python -m pytest -v`

The deterministic evidence engine provides a fallback when Gemini is unavailable. Gemini responses may vary between runs.

## 5. Safety Constraints

- Read-only evidence investigation.
- Evidence citation verification.
- Sensitive information masking.
- Human-gated remediation.
- No automatic infrastructure modification.
