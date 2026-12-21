import json
from types import SimpleNamespace

from nexus.planner import InvestigationPlanner
from nexus.tools import InvestigationTools


def create_tools(settings, presets):
    signal = presets["SYN-SIG-POOL"]

    tools = InvestigationTools(
        settings,
        signal["asset_id"],
        signal["ts"],
    )

    return signal, tools


def test_planner_fallback(settings, presets):
    signal, tools = create_tools(settings, presets)

    planner = InvestigationPlanner(
        api_key="",
        max_steps=3,
    )

    result = planner.run(signal, tools)

    assert result["read_only"] is True
    assert len(result["investigation_trace"]) == 3
    assert result["model_calls"] == 0
    assert len(result["evidence"]) > 0


def test_planner_step_limit(settings, presets):
    signal, tools = create_tools(settings, presets)

    planner = InvestigationPlanner(
        api_key="",
        max_steps=2,
    )

    result = planner.run(signal, tools)

    assert len(result["investigation_trace"]) <= 2


def test_planner_read_only(settings, presets):
    signal, tools = create_tools(settings, presets)

    before = settings.db_path.read_bytes()

    planner = InvestigationPlanner(api_key="")
    planner.run(signal, tools)

    after = settings.db_path.read_bytes()

    assert before == after


def test_ai_tool_selection(settings, presets):
    signal, tools = create_tools(settings, presets)

    def generate_content(**kwargs):
        return SimpleNamespace(
            text=json.dumps({
                "action": "investigate",
                "tool": "get_metrics",
                "hypothesis": "Metric anomaly",
                "reason": "Inspect abnormal metrics",
            }),
            usage_metadata=SimpleNamespace(
                total_token_count=100
            ),
        )

    client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=generate_content
        )
    )

    planner = InvestigationPlanner(
        api_key="",
        client=client,
        max_steps=1,
    )

    result = planner.run(signal, tools)

    assert result["model_calls"] == 1
    assert result["known_total_tokens"] == 100
    assert result["investigation_trace"][0]["tool"] == "get_metrics"
    assert result["investigation_trace"][0]["mode"] == "ai"
