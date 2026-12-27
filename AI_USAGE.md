# AI Usage Declaration — NEXUS AI

**Team:** NeuroNex  
**Institution:** National Engineering College, Kovilpatti  
**Hackathon:** IITM FedEx SMART Center Hackathon — Level 2

## 1. AI Tools Used

- Google Gemini: Autonomous investigation planning, incident analysis, evidence review and remediation recommendations.
- ChatGPT: Development assistance, debugging, documentation and testing guidance.

## 2. Model and Configuration

| Parameter | Value |
|---|---|
| Provider | Google |
| Model version | gemini-3.5-flash-lite |
| Temperature | 0.2 |
| Model seed | Not configured (null) |
| Integration | Google GenAI Python SDK |
| Fallback | Local evidence-based reasoning engine |

## 3. Actual Runtime Usage

The following measurements were recorded during a live synthetic investigation on 27 December 2026.

- Case ID: NX-4908D35149
- Scenario: Database connection pool exhaustion
- Asset: SCAN-14

| Usage metric | Recorded value |
|---|---:|
| Planner model calls | 6 |
| Review model calls | 1 |
| Total model calls | 7 |
| Successful model calls | 6 |
| Planner tool calls | 5 |
| Known input tokens | 8,025 |
| Known output tokens | 1,077 |
| Known total tokens | 9,102 |
| Token usage complete | False |

Complete token usage was unavailable. The reported token count represents recorded usage only and is not an estimate of the complete total.

These measurements apply to the specified investigation, not cumulative project development or all remediation requests.

## 4. External Services

- Google Gemini API — AI investigation and recommendation generation.
- Vercel — Live application hosting.
- GitHub — Source code repository and version control.
- GitHub Actions — Automated testing.

SQLite is used for local synthetic evidence and case storage.

## 5. AI Safety and Governance

- Read-only evidence collection.
- Sensitive information masking before AI processing.
- Validation of retrieved evidence references.
- Rejection of unsupported AI recommendations.
- Deterministic fallback when AI services fail.
- Untrusted operational records treated as data rather than instructions.
- Mandatory human approval gate.
- No autonomous remediation or infrastructure modification.

## 6. Data Declaration

All demonstration assets, logs, metrics and incidents are synthetic. No real production data is used in the demonstration.

## 7. Human Responsibility

The team is responsible for reviewing, testing and validating the submitted implementation. NEXUS AI provides decision support and stops at the human approval gate.

## 8. Usage Limitations

Token consumption and model responses may vary between investigations. Runtime usage is recorded for individual investigations. Complete cumulative development-time AI usage is unavailable.
