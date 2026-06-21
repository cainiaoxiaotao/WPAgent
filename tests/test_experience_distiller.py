from agent.evolution.distiller import ExperienceDistiller
from agent.evolution.skill_registry import SkillRegistry
from agent.evolution.trace_store import TraceRecorder, TraceStore


def test_distiller_creates_candidate_only_from_validated_trace(tmp_path):
    trace_root = tmp_path / "traces"
    knowledge_root = tmp_path / "knowledge"
    recorder = TraceRecorder("p", "wrf", "m", "openai", "s", [], trace_root)
    recorder.tool_start("g", "generate_namelist", {})
    recorder.tool_end("g", "success", {
        "status": "succeeded",
        "params_used": {
            "max_dom": 1,
            "dx": [9000],
            "time_step": 36,
            "physics": {"mp_physics": [8]},
        },
    })
    recorder.tool_start("v", "validate_output", {})
    recorder.tool_end("v", "success", {
        "status": "ok",
        "all_checks_passed": True,
    })
    recorder.finalize("completed", "done")

    registry = SkillRegistry(knowledge_root)
    distiller = ExperienceDistiller(TraceStore(trace_root), registry)
    candidate = distiller.distill("p", recorder.run_id)

    assert candidate is not None
    assert candidate["recommended_params"]["time_step"] == 36
    assert candidate["conditions"]["inner_dx_m"] == 9000
    assert candidate["status"] == "candidate"


def test_distiller_skips_failed_quality_gate(tmp_path):
    trace_root = tmp_path / "traces"
    recorder = TraceRecorder("p", "wrf", "m", "openai", "s", [], trace_root)
    recorder.tool_start("v", "validate_output", {})
    recorder.tool_end("v", "success", {
        "status": "ok",
        "all_checks_passed": False,
    })
    recorder.finalize("completed", "done")

    distiller = ExperienceDistiller(
        TraceStore(trace_root),
        SkillRegistry(tmp_path / "knowledge"),
    )
    assert distiller.distill("p", recorder.run_id) is None
