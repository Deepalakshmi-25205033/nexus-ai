import json
from types import SimpleNamespace

from nexus.agent import investigate
from nexus.gemini import GeminiAnalyst
from tests.conftest import to_signal


class FakeModels:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.prompts = reply, error, []

    def generate_content(self, model, contents, config=None):
        self.prompts.append(contents)
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.reply)


def analyst(reply=None, error=None):
    models = FakeModels(reply, error)
    return GeminiAnalyst("", "gemini-test", client=SimpleNamespace(models=models)), models


def reply(ids, agrees=True):
    return json.dumps({"narrative": "Pool exhaustion on DB-01 caused timeouts.", "cited_evidence_ids": ids,
                       "agrees_with_engine": agrees, "concerns": [], "next_checks": ["Review pool size"]})


def test_accepted_review_uses_only_retrieved_ids(settings, presets):
    fake, models = analyst(reply(["log-db-pool", "signal:input"]))
    report, md = investigate(settings, to_signal(presets["SYN-SIG-POOL"]), analyst=fake)
    assert report["ai_review"]["status"] == "accepted"
    assert report["investigation_mode"] == "gemini-assisted"
    assert report["narrative"]
    assert "sk-synthetic" not in models.prompts[0]
    assert "alex.rivera@example.test" not in models.prompts[0]


def test_hallucinated_ids_are_rejected(settings, presets):
    fake, _ = analyst(reply(["log-made-up"]))
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]), analyst=fake)
    assert report["ai_review"]["status"] == "rejected"
    assert report["investigation_mode"] == "local-fallback"
    assert report["narrative"] is None


def test_api_failure_falls_back_to_local_engine(settings, presets):
    fake, _ = analyst(error=RuntimeError("quota exceeded"))
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]), analyst=fake)
    assert report["ai_review"]["status"] == "error"
    assert report["verdict"] == "incident"


def test_disagreement_lowers_confidence(settings, presets):
    base, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]))
    fake, _ = analyst(reply(["log-db-pool"], agrees=False))
    report, _ = investigate(settings, to_signal(presets["SYN-SIG-POOL"]), analyst=fake)
    assert report["confidence"]["score"] < base["confidence"]["score"]


def test_api_key_never_appears_in_errors():
    models = FakeModels(error=RuntimeError("bad key AIzaSECRETKEY123"))
    fake = GeminiAnalyst("AIzaSECRETKEY123", "m", client=SimpleNamespace(models=models))
    result = fake.review({}, {"signal:input"})
    assert "AIzaSECRETKEY123" not in result["error"]


def test_disabled_without_key():
    assert GeminiAnalyst("", "m").enabled is False
