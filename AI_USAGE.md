# AI Usage Declaration — NEXUS AI

**Team:** NeuroNex  
**Institution:** National Engineering College, Kovilpatti

## 1. AI Tools Used

- Google Gemini — incident analysis and remediation recommendations.
- ChatGPT — development assistance, debugging, documentation and testing guidance.

## 2. Model Used

- Provider: Google Gemini
- Model: `gemini-3.5-flash-lite`

## 3. Purpose of AI Integration

- Evidence-based root cause diagnosis.
- Incident analysis and explanation.
- Remediation recommendation generation.
- Decision-support assistance.

## 4. AI Safety and Governance

- Sensitive information is masked before model processing.
- AI recommendations must reference retrieved evidence.
- Invalid recommendations are rejected.
- A deterministic fallback is available when AI services fail.
- Remediation remains advisory and requires human approval.
- No autonomous production changes are performed.

## 5. Data Declaration

All demonstration data is synthetic. No real production data is used in the demonstration.

## 6. Human Responsibility

The team is responsible for reviewing, validating and testing the submitted implementation. AI-generated recommendations do not replace authorized human decisions.
