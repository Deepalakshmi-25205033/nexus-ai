import pytest

from nexus.tools import InvestigationTools


def create_tools(settings, presets):
    signal = presets["SYN-SIG-POOL"]

    return InvestigationTools(
        settings,
        signal["asset_id"],
        signal["ts"],
    )


def test_log_retrieval(settings, presets):
    tools = create_tools(settings, presets)
    records = tools.execute("get_logs")

    assert len(records) > 0
    assert all(r["kind"] == "log" for r in records)


def test_metric_retrieval(settings, presets):
    tools = create_tools(settings, presets)
    records = tools.execute("get_metrics")

    assert len(records) > 0
    assert all(r["kind"] == "metric" for r in records)


def test_unauthorized_tool(settings, presets):
    tools = create_tools(settings, presets)

    with pytest.raises(PermissionError):
        tools.execute("delete_database")


def test_tool_usage(settings, presets):
    tools = create_tools(settings, presets)

    tools.execute("get_logs")
    tools.execute("get_metrics")

    usage = tools.get_usage()

    assert usage["tool_call_total"] == 2
    assert usage["unique_evidence_total"] > 0


def test_database_unchanged(settings, presets):
    tools = create_tools(settings, presets)

    before = settings.db_path.read_bytes()

    for name in tools.available_tools():
        tools.execute(name)

    after = settings.db_path.read_bytes()

    assert before == after
