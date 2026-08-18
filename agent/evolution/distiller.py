"""Distill successful traces into reviewable skill candidates."""

from __future__ import annotations

from agent.evolution.skill_registry import SkillRegistry
from agent.evolution.utils import stable_hash
from app.common.agent_run import AgentRunManager
from app.common.trace import TraceManager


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
        registry: SkillRegistry | None = None,
    ):
        self.registry = registry or SkillRegistry()

    def distill(
        self,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> dict | None:
        agent_run = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if agent_run is None or agent_run.lifecycle_status != "completed":
            return None

        tool_calls = self._tool_calls_from_events(
            project_id,
            conversation_id,
            agent_run_id,
        )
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
            if (
                call.get("name") == "generate_palm_namelist"
                and isinstance(call.get("output"), dict)
            ) or (
                call.get("name") == "apply_changes"
                and isinstance(call.get("output"), dict)
                and call["output"].get("status") == "applied"
            )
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
        evidence = [f"trace:{project_id}/{conversation_id}/{agent_run_id}"]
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
            title=f"{stage.upper()} 成功轨迹提炼 {agent_run_id}",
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

    def _tool_calls_from_events(
        self,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> list[dict]:
        events = TraceManager.read_events(project_id, conversation_id, agent_run_id)
        calls_by_id: dict[str, dict] = {}
        ordered_calls: list[dict] = []

        for event in events:
            payload = event.payload or {}
            tool_call_id = str(payload.get("tool_call_id") or "")
            if event.event_type == "tool_start":
                call = {
                    "tool_call_id": tool_call_id,
                    "name": payload.get("tool", ""),
                    "input": payload.get("input", {}),
                    "status": "running",
                    "output": None,
                }
                if tool_call_id:
                    calls_by_id[tool_call_id] = call
                ordered_calls.append(call)
            elif event.event_type == "tool_end":
                call = calls_by_id.get(tool_call_id)
                if call is None:
                    call = {
                        "tool_call_id": tool_call_id,
                        "name": payload.get("tool", ""),
                        "input": {},
                    }
                    ordered_calls.append(call)
                call["name"] = call.get("name") or payload.get("tool", "")
                call["status"] = payload.get("status", "")
                call["output"] = payload.get("output")

        return ordered_calls
