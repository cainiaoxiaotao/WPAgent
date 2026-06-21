"""Distill successful traces into reviewable skill candidates."""

from __future__ import annotations

from agent.evolution.skill_registry import SkillRegistry
from agent.evolution.trace_store import TraceStore
from agent.evolution.utils import stable_hash


def _gate_passed(output: dict) -> bool:
    if not isinstance(output, dict):
        return False
    if output.get("status") in {"failed", "error", "rejected"}:
        return False
    for key in ("passed", "valid", "all_checks_passed"):
        if key in output and output[key] is False:
            return False
    plausibility = output.get("plausibility", {})
    if isinstance(plausibility, dict) and plausibility.get("implausible", 0) > 0:
        return False
    return True


class ExperienceDistiller:
    def __init__(
        self,
        trace_store: TraceStore | None = None,
        registry: SkillRegistry | None = None,
    ):
        self.trace_store = trace_store or TraceStore()
        self.registry = registry or SkillRegistry()

    def distill(self, project_id: str, run_id: str) -> dict | None:
        trace = self.trace_store.get_trace(project_id, run_id)
        if not trace or trace.get("status") != "completed":
            return None

        tool_calls = trace.get("tool_calls", [])
        gates = [
            call for call in tool_calls
            if call.get("name") in {"check_guard", "check_requirement", "validate_output"}
        ]
        if not gates or not all(_gate_passed(call.get("output", {})) for call in gates):
            return None

        generated = next(
            (call for call in reversed(tool_calls)
             if call.get("name") in {"generate_namelist", "generate_palm_namelist"}
             and isinstance(call.get("output"), dict)),
            None,
        )
        changes = [
            call for call in tool_calls
            if call.get("name") in {"apply_changes", "generate_palm_namelist"}
            and isinstance(call.get("output"), dict)
        ]

        recommended_params = {}
        conditions = {}
        stage = "wrf"
        if generated:
            output = generated["output"]
            used = output.get("params_used", {})
            if generated.get("name") == "generate_palm_namelist":
                stage = "palm"
            if stage == "wrf":
                dx = used.get("dx", [])
                conditions = {
                    "stage": "wrf",
                    "max_dom": used.get("max_dom"),
                    "inner_dx_m": dx[-1] if isinstance(dx, list) and dx else None,
                }
                recommended_params.update(used.get("physics", {}))
                if "time_step" in used:
                    recommended_params["time_step"] = used["time_step"]
            else:
                conditions = {"stage": "palm"}

        for call in changes:
            output = call["output"]
            for change in output.get("changes", []):
                name = change.get("parameter") or change.get("param")
                if name:
                    recommended_params[name] = change.get("new_value", change.get("value"))

        recommended_params = {
            key: value for key, value in recommended_params.items()
            if value is not None
        }
        if not recommended_params:
            return None

        procedure = [
            {"tool": call.get("name"), "status": call.get("status")}
            for call in tool_calls
            if call.get("name")
        ]
        evidence = [f"trace:{project_id}/{run_id}"]
        signature = stable_hash({
            "conditions": conditions,
            "recommended_params": recommended_params,
        })

        for candidate in self.registry.list_candidates():
            if candidate.get("signature") == signature:
                existing_evidence = candidate.setdefault("evidence", [])
                if evidence[0] not in existing_evidence:
                    existing_evidence.append(evidence[0])
                    candidate["evidence_count"] = len(existing_evidence)
                    self.registry.save_candidate(candidate)
                return candidate
        for skill in self.registry.list_skills():
            if skill.get("signature") == signature:
                return None

        candidate = self.registry.create_candidate(
            title=f"{stage.upper()} 成功轨迹提炼 {run_id}",
            summary="由通过质量门的完整执行轨迹自动提炼，发布前必须运行回归评测并人工确认。",
            conditions=conditions,
            recommended_params=recommended_params,
            procedure=procedure,
            evidence=evidence,
            tags=[stage, "auto-distilled"],
            created_by="trace_distiller",
        )
        candidate["signature"] = signature
        candidate["evidence_count"] = 1
        self.registry.save_candidate(candidate)
        return candidate
