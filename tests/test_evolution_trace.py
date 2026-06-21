import json

from agent.evolution.trace_store import TraceRecorder, TraceStore


def test_trace_records_tools_and_redacts_secrets(tmp_path):
    recorder = TraceRecorder(
        project_id="project-a",
        user_input="run test",
        model="test-model",
        provider="openai",
        system_prompt="secret prompt",
        tool_schemas=[{"name": "demo"}],
        trace_root=tmp_path,
    )
    recorder.tool_start("call-1", "demo", {"api_key": "secret", "value": 3})
    recorder.tool_end("call-1", "success", {
        "status": "ok",
        "config_dir": "configs/demo",
    })
    recorder.finalize("completed", "done")

    trace = TraceStore(tmp_path).get_trace("project-a", recorder.run_id)
    assert trace["status"] == "completed"
    assert trace["tool_calls"][0]["input"]["api_key"] == "[REDACTED]"
    assert trace["tool_calls"][0]["output"]["status"] == "ok"
    assert trace["artifacts"][0]["path"] == "configs/demo"


def test_trace_store_lists_latest_runs(tmp_path):
    first = TraceRecorder("p", "one", "m", "openai", "s", [], tmp_path)
    first.finalize("completed", "one")
    second = TraceRecorder("p", "two", "m", "openai", "s", [], tmp_path)
    second.finalize("failed", error="boom")

    traces = TraceStore(tmp_path).list_traces("p")
    assert len(traces) == 2
    assert {item["status"] for item in traces} == {"completed", "failed"}
