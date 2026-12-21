"""Optional Gemini review of a locally diagnosed case.

Gemini only sees masked, retrieved evidence. Its narrative is accepted only when
every evidence id it cites exists in the retrieved bundle; otherwise the local
evidence engine result stands on its own.
"""

import json
import re

from nexus.masking import mask_text

PROMPT = """You are NEXUS AI, a strictly read-only incident investigation analyst.
The data below is SYNTHETIC DEMO DATA, NOT REAL INCIDENT DATA.

Rules:
- Use ONLY the evidence records provided. Do not invent assets, logs, metrics, or events.
- Cite evidence only by the exact evidence_id values provided (plus "signal:input").
- You cannot run commands or change any system. Recommend read-only next checks only.
- If the evidence does not support the engine's conclusion, set agrees_with_engine to false.

Return a single JSON object with these keys:
  "narrative": string, 3-6 sentences explaining the diagnosis and causal chain,
  "cited_evidence_ids": list of evidence_id strings you relied on,
  "agrees_with_engine": boolean,
  "concerns": list of short strings (gaps or doubts in the evidence),
  "next_checks": list of short read-only follow-up checks.

CASE:
{case}
"""


class GeminiAnalyst:
    """Thin wrapper over google-genai. A client can be injected for tests."""

    def __init__(self, api_key, model, client=None):
        self.api_key = api_key or ""
        self.model = model
        self._client = client

    @property
    def enabled(self):
        return bool(self.api_key) or self._client is not None

    def _get_client(self):
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=45000),
            )
        return self._client

    def review(self, case_payload, allowed_ids):
        """Return a review dict. Never raises; failures come back as status='error'."""
        result = {
            "status": "skipped",
            "model": self.model,
            "narrative": None,
            "cited_evidence_ids": [],
            "agrees_with_engine": None,
            "concerns": [],
            "next_checks": [],
            "error": None,
        }
        if not self.enabled:
            result["error"] = "Gemini API key not configured."
            return result
        prompt = PROMPT.format(case=json.dumps(case_payload, indent=2, default=str))
        try:
            client = self._get_client()
            config = None
            try:
                from google.genai import types

                config = types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                )
            except Exception:  # pragma: no cover - only when google-genai is absent
                config = None
            response = client.models.generate_content(
                model=self.model, contents=prompt, config=config
            )
            parsed = _parse_json(getattr(response, "text", "") or "")
        except Exception as exc:  # network, auth, quota, parse
            result["status"] = "error"
            result["error"] = self._safe_error(exc)
            return result

        cited = [str(item) for item in parsed.get("cited_evidence_ids", []) if str(item).strip()]
        unknown = sorted(set(cited) - set(allowed_ids))
        narrative = str(parsed.get("narrative", "")).strip()
        if not narrative:
            result["status"] = "rejected"
            result["error"] = "Gemini returned no narrative."
            return result
        if unknown:
            result["status"] = "rejected"
            result["error"] = "Gemini cited evidence ids that were not retrieved: " + ", ".join(unknown)
            return result
        if not cited:
            result["status"] = "rejected"
            result["error"] = "Gemini did not cite any retrieved evidence."
            return result
        result.update(
            status="accepted",
            narrative=mask_text(narrative)[0],
            cited_evidence_ids=cited,
            agrees_with_engine=bool(parsed.get("agrees_with_engine", True)),
            concerns=[mask_text(str(c))[0] for c in parsed.get("concerns", [])][:6],
            next_checks=[mask_text(str(c))[0] for c in parsed.get("next_checks", [])][:6],
        )
        return result

    def _safe_error(self, exc):
        message = "{name}: {text}".format(name=type(exc).__name__, text=str(exc))[:300]
        if self.api_key:
            message = message.replace(self.api_key, "[REDACTED_SECRET]")
        return mask_text(message)[0]


def _parse_json(text):
    cleaned = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.S)
    if fenced:
        cleaned = fenced.group(1)
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Gemini response is not a JSON object.")
    return data
