"""Validate optimization review or Candidate-comparison completion bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any


DECISIONS = {
    "accept_candidate",
    "keep_baseline",
    "continue_iteration",
    "request_more_evidence",
    "request_user_decision",
    "repair_experiment",
}
ALLOWED_DECISIONS = {
    "invalid_experiment": {"repair_experiment"},
    "inconclusive": {
        "request_more_evidence",
        "request_user_decision",
        "continue_iteration",
        "keep_baseline",
    },
    "rejected": {
        "keep_baseline",
        "continue_iteration",
        "request_user_decision",
    },
    "supported": {
        "accept_candidate",
        "keep_baseline",
        "continue_iteration",
        "request_more_evidence",
        "request_user_decision",
    },
}
DECISION_BASES = {"baseline_review", "candidate_comparison"}
GENERIC_EXECUTORS = {"execute_python", "ssh_execute", "bash", "python"}
WPAGENT_EXTERNAL_REF_TYPES = {
    "wpagent_simulation_case",
    "wpagent_software_run",
    "wpagent_config_version",
    "wpagent_artifact",
    "external_simulation_case",
    "external_software_run",
    "external_artifact",
}

_DECISION_DEFERRAL_PATTERNS = (
    r"不(?:要|用)?替我.{0,12}(?:决定|选择|接受|回退)",
    r"(?:不|不要|暂不|尚未|先不).{0,12}(?:决定|选择|接受|回退)",
    r"(?:只|仅|先).{0,8}(?:比较|分析|评估|汇报|报告)",
    r"(?:比较|分析|评估).{0,12}(?:但|且)?不.{0,8}(?:决定|选择)",
    r"\b(?:do not|don't|without|not)\s+(?:make\s+)?(?:a\s+)?decision\b",
    r"\b(?:compare|analyse|analyze|review)\s+only\b",
    r"\bno\s+(?:final\s+)?decision\b",
    r"\bleave\s+the\s+decision\b",
)
_NEGATED_ACTION_PATTERNS = (
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:接受|采纳|运行|执行|采用|使用|保留|回退|迭代|优化|"
    r"candidate|baseline|方案|候选|基线)",
    r"\b(?:do not|don't|not|never|decline|reject|cancel|stop)\b.{0,40}"
    r"\b(?:accept|adopt|run|execute|keep|revert|iterate|candidate|baseline)\b",
)
_NEGATED_KEEP_BASELINE_PATTERNS = (
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:保留|保持|继续使用|回退|退回|采用|选择).{0,16}"
    r"(?:baseline|基线|原方案|原结果|原配置)",
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:baseline|基线|原方案|原结果|原配置)",
    r"\b(?:do not|don't|not|never|decline|reject|cancel|stop)\b.{0,40}"
    r"\b(?:keep|retain|revert\s+to|return\s+to|use)\b.{0,40}"
    r"\bbaseline\b",
)
_NEGATED_RUN_CANDIDATE_PATTERNS = (
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:运行|执行|开始|实施|尝试|测试).{0,16}"
    r"(?:candidate|候选|方案[\w-]*)",
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:candidate|候选|方案[\w-]*).{0,16}"
    r"(?:运行|执行|开始|实施|尝试|测试)",
    r"\b(?:do not|don't|not|never|decline|reject|cancel|stop)\b.{0,40}"
    r"\b(?:run|execute|start|test|try)\b.{0,40}"
    r"\b(?:candidate|option|plan|scheme)\b",
)
_NEGATED_REUSE_CANDIDATE_PATTERNS = (
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:复用|引用|使用|比较|回顾|离线比较).{0,20}"
    r"(?:candidate|候选|方案[\w-]*|已有结果|已有输出)",
    r"(?:不|不要|别|拒绝|取消|停止|暂不|先不).{0,12}"
    r"(?:candidate|候选|方案[\w-]*|已有结果|已有输出).{0,20}"
    r"(?:复用|引用|使用|比较|回顾|离线比较)",
    r"\b(?:do not|don't|not|never|decline|reject|cancel|stop)\b.{0,40}"
    r"\b(?:reuse|use|compare|review)\b.{0,40}"
    r"\b(?:existing|completed)?\s*(?:candidate|output|result|run)\b",
)
_PROTECTIVE_NO_RERUN_PATTERNS = (
    r"(?:不|不要|别).{0,4}(?:重新|再次|重复)?(?:运行|执行).{0,24}"
    r"(?:wrf|palm|palmpy|wrf4palm)",
    r"\b(?:do not|don't|not)\s+(?:rerun|re-run|run|execute)\b.{0,40}"
    r"\b(?:wrf|palm|palmpy|wrf4palm)\b",
)
_BENIGN_NEGATION_PATTERNS = (
    r"(?:保持|维持).{0,16}(?:物理参数|参数|配置|方案).{0,8}不变",
    r"不(?:改变|修改|调整|更改).{0,16}(?:物理参数|参数|配置|机制|方案)",
    r"不(?:足以|够|充分).{0,16}(?:替代|取代|支持|证明|接受|采纳).{0,16}"
    r"(?:baseline|基线|candidate|候选|方案[\w-]*)",
    r"不(?:再)?继续.{0,16}(?:新的?|下一轮|额外).{0,16}"
    r"(?:candidate|候选|方案[\w-]*|迭代|优化)",
    r"\b(?:keep|leave|hold).{0,20}(?:physics|parameters|configuration)"
    r".{0,20}(?:unchanged|fixed)\b",
    r"\b(?:insufficient|not enough|not sufficient).{0,40}"
    r"(?:replace|support|accept|adopt).{0,40}\b(?:baseline|candidate)\b",
    r"\b(?:do not|don't|not).{0,20}(?:continue|start).{0,30}"
    r"(?:new|another|next).{0,20}(?:candidate|iteration)\b",
)
_ACTION_CONFIRMATION_PATTERNS = {
    "run_candidate": (
        r"(?:运行|执行|开始|实施|采用|使用|尝试|测试).{0,16}"
        r"(?:candidate|候选|方案[\w-]*)",
        r"(?:candidate|候选|方案[\w-]*).{0,16}"
        r"(?:运行|执行|开始|实施|采用|使用|尝试|测试)",
        r"(?:好|可以|同意|确认).{0,12}(?:candidate|候选|方案[\w-]+)",
        r"\b(?:run|execute|start|test|try|use|proceed\s+with)\b.{0,40}"
        r"\b(?:candidate|option|plan|scheme)\b",
    ),
    "reuse_candidate": (
        r"\breuse_candidate\b",
        r"(?:复用|引用|使用|回顾|离线比较|只做.{0,8}比较).{0,24}"
        r"(?:已有|已完成|旧|历史)?.{0,8}"
        r"(?:candidate|候选|方案[\w-]*|输出|结果|运行)",
        r"(?:candidate|候选|方案[\w-]*|输出|结果|运行).{0,24}"
        r"(?:复用|引用|使用|回顾|离线比较|比较)",
        r"\b(?:reuse|use|compare|review)\b.{0,40}"
        r"\b(?:existing|completed|previous|old)\b.{0,20}"
        r"\b(?:candidate|output|result|run)\b",
    ),
    "accept_candidate": (
        r"\baccept_candidate\b",
        r"(?:接受|采纳|选定|确定采用).{0,16}"
        r"(?:candidate|候选|方案[\w-]*)",
        r"(?:candidate|候选|方案[\w-]*).{0,16}"
        r"(?:作为最终|设为基线|正式采用|接受|采纳)",
        r"\b(?:accept|adopt|select|approve)\b.{0,40}\bcandidate\b",
    ),
    "keep_baseline": (
        r"\bkeep_baseline\b",
        r"(?:保留|保持|继续使用|回退|退回|采用|选择).{0,16}"
        r"(?:baseline|基线|原方案|原结果|原配置)",
        r"(?:baseline|基线|原方案|原结果|原配置).{0,16}"
        r"(?:保留|保持|继续使用|回退|退回|采用|选择)",
        r"(?:不接受|不采纳|拒绝|放弃).{0,16}"
        r"(?:candidate|候选|方案[\w-]*)",
        r"(?:candidate|候选|方案[\w-]*).{0,16}"
        r"(?:不接受|不采纳|拒绝|放弃)",
        r"\b(?:reject|decline|do not accept|don't accept)\b.{0,40}"
        r"\bcandidate\b",
        r"\b(?:keep|retain|revert\s+to|return\s+to|use)\b.{0,40}"
        r"\bbaseline\b",
    ),
    "continue_iteration": (
        r"\bcontinue_iteration\b",
        r"(?:继续|开始|进行|再).{0,12}(?:迭代|优化|下一轮)",
        r"(?:迭代|优化|下一轮).{0,12}(?:继续|开始|进行)",
        r"\b(?:continue|start|run|proceed\s+with)\b.{0,30}"
        r"\b(?:iteration|optimisation|optimization|next\s+round)\b",
    ),
}


def _canonical_path(value: str | Path) -> Path:
    """Resolve a path after removing Windows extended-length aliases."""
    text = str(value)
    if text.startswith("\\\\?\\UNC\\"):
        text = "\\\\" + text[8:]
    elif text.startswith("\\\\?\\"):
        text = text[4:]
    return Path(text).resolve()


def _filesystem_path(value: str | Path) -> Path:
    """Return a Windows extended-length path for filesystem operations."""
    path = Path(value)
    if os.name != "nt":
        return path
    text = str(path.absolute())
    if text.startswith("\\\\?\\"):
        return Path(text)
    if text.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + text)


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a JSON object."""
    with _filesystem_path(path).open("r", encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def load_json_array(path: str | Path) -> list[dict[str, Any]]:
    """Load a JSON array of message objects."""
    with _filesystem_path(path).open("r", encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, list) or any(
        not isinstance(item, dict) for item in value
    ):
        raise ValueError(f"Expected JSON object array: {path}")
    return value


def write_json(path: str | Path, value: dict[str, Any]) -> None:
    """Write a JSON object with stable formatting."""
    output = _filesystem_path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def _text(value: Any) -> str:
    """Return a stripped string for validation."""
    return value.strip() if isinstance(value, str) else ""


def _json_hash(value: dict[str, Any]) -> str:
    """Return canonical JSON SHA-256."""
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _script_hash(path: Path) -> str:
    """Return one script SHA-256 fingerprint."""
    return hashlib.sha256(_filesystem_path(path).read_bytes()).hexdigest()


def _message_hash(content: str) -> str:
    """Return the confirmation hash used by optimization records."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _normalized_confirmation_text(content: str) -> str:
    """Normalize one user message for conservative action matching."""
    return unicodedata.normalize("NFKC", content).casefold()


def _remove_protective_no_rerun_text(content: str) -> str:
    """Remove operational guardrails before checking decision negation."""
    cleaned = content
    for pattern in _PROTECTIVE_NO_RERUN_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def _remove_benign_negation_text(content: str) -> str:
    """Remove scientific guardrails that are not user refusals."""
    cleaned = _remove_protective_no_rerun_text(content)
    for pattern in _BENIGN_NEGATION_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def _confirmation_supports_action(content: str, action: str) -> bool:
    """Return whether a message explicitly and positively authorizes an action."""
    normalized = _normalized_confirmation_text(content)
    negation_text = _remove_benign_negation_text(normalized)
    positive = any(
        re.search(pattern, normalized, flags=re.IGNORECASE)
        for pattern in _ACTION_CONFIRMATION_PATTERNS.get(action, ())
    )
    decision_deferral_blocks_action = action != "run_candidate" and not positive
    if decision_deferral_blocks_action:
        if any(
            re.search(pattern, normalized, flags=re.IGNORECASE)
            for pattern in _DECISION_DEFERRAL_PATTERNS
        ):
            return False
    negated_patterns = (
        _NEGATED_RUN_CANDIDATE_PATTERNS
        if action == "run_candidate"
        else _NEGATED_REUSE_CANDIDATE_PATTERNS
        if action == "reuse_candidate"
        else _NEGATED_KEEP_BASELINE_PATTERNS
        if action == "keep_baseline"
        else _NEGATED_ACTION_PATTERNS
    )
    if any(
        re.search(pattern, negation_text, flags=re.IGNORECASE)
        for pattern in negated_patterns
    ):
        return False
    return positive


def _candidate_confirmation_expectation(
    experiment: dict[str, Any],
) -> tuple[str, str]:
    """Return the required confirmation scope/action for Candidate evidence."""
    candidate = experiment.get("candidate")
    mode = ""
    if isinstance(candidate, dict):
        mode = _text(candidate.get("execution_mode"))
    if mode in {
        "existing_candidate_run",
        "existing_software_run",
        "offline_reuse",
        "reuse_existing_run",
    }:
        return "candidate_reuse", "reuse_candidate"
    return "candidate_execution", "run_candidate"


def _validate_confirmation(
    value: Any,
    messages: list[dict[str, Any]] | None,
    *,
    expected_scope: str,
    expected_action: str,
    prefix: str,
    errors: list[str],
) -> None:
    """Verify a confirmation against one persisted user message."""
    if not isinstance(value, dict):
        errors.append(f"{prefix} must be an object")
        return
    if value.get("status") != "confirmed":
        errors.append(f"{prefix}.status must be confirmed")
    message_id = _text(value.get("message_id"))
    if not message_id:
        errors.append(f"{prefix}.message_id must be non-empty")
    if value.get("scope") != expected_scope:
        errors.append(f"{prefix}.scope must be {expected_scope}")
    if value.get("action") != expected_action:
        errors.append(f"{prefix}.action must be {expected_action}")
    recorded_content = value.get("message_content")
    if not _text(recorded_content):
        errors.append(f"{prefix}.message_content must be non-empty")
    if not _text(value.get("message_sha256")):
        errors.append(f"{prefix}.message_sha256 must be non-empty")
    if messages is None:
        errors.append(
            f"{prefix} cannot be verified without persisted conversation "
            "messages"
        )
        return
    matches = [
        item
        for item in messages
        if isinstance(item, dict) and item.get("message_id") == message_id
    ]
    if len(matches) != 1:
        errors.append(
            f"{prefix}.message_id does not identify exactly one persisted "
            "message"
        )
        return
    message = matches[0]
    if message.get("role") != "user":
        errors.append(f"{prefix}.message_id must reference a user message")
    actual_content = message.get("content")
    if not isinstance(actual_content, str) or not actual_content.strip():
        errors.append(f"{prefix} references an empty user message")
        return
    if recorded_content != actual_content:
        errors.append(
            f"{prefix}.message_content does not match the persisted message"
        )
    if value.get("message_sha256") != _message_hash(actual_content):
        errors.append(
            f"{prefix}.message_sha256 does not match the persisted message"
        )
    if not _confirmation_supports_action(actual_content, expected_action):
        errors.append(
            f"{prefix} message does not explicitly authorize "
            f"{expected_action}"
        )


def _validate_pending_user_decision(
    decision: dict[str, Any],
    errors: list[str],
) -> None:
    """Require a non-terminal decision record without fabricated confirmation."""
    if decision.get("user_confirmation_required") is not True:
        errors.append(
            "request_user_decision requires "
            "user_confirmation_required=true"
        )
    confirmation = decision.get("user_confirmation")
    if isinstance(confirmation, dict) and confirmation.get("status") == (
        "confirmed"
    ):
        errors.append(
            "request_user_decision must not contain a confirmed "
            "user_confirmation"
        )


def _validate_utf8_documents(
    decision: dict[str, Any],
    expected: dict[str, dict[str, Any]],
    base_dir: Path,
    errors: list[str],
) -> None:
    """Verify canonical optimization JSON files and strict UTF-8 encoding."""
    document_paths = decision.get("document_paths")
    if not isinstance(document_paths, dict):
        errors.append("optimization_decision.document_paths must be an object")
        return
    base = _canonical_path(base_dir)
    for name, expected_value in expected.items():
        raw_path = document_paths.get(name)
        if not _text(raw_path):
            errors.append(f"document_paths.{name} must be non-empty")
            continue
        path = Path(raw_path)
        if not path.is_absolute():
            path = base / path
        path = _canonical_path(path)
        if not path.is_relative_to(base):
            errors.append(f"document_paths.{name} is outside the work directory")
            continue
        try:
            content = _filesystem_path(path).read_text(
                encoding="utf-8",
                errors="strict",
            )
        except (OSError, UnicodeError) as exc:
            errors.append(
                f"document_paths.{name} is missing or not strict UTF-8: {exc}"
            )
            continue
        try:
            loaded = json.loads(content)
        except json.JSONDecodeError as exc:
            errors.append(f"document_paths.{name} is invalid JSON: {exc}")
            continue
        if not isinstance(loaded, dict) or _json_hash(loaded) != _json_hash(
            expected_value
        ):
            errors.append(
                f"document_paths.{name} does not match the validated object"
            )


def _validate_managed_workdir(
    base_dir: Path,
    expected_workdir: str | Path | None,
    *,
    decision_basis: Any,
    candidate_run_id: Any,
    errors: list[str],
) -> None:
    """Require the canonical Runtime-owned directory for this decision branch."""
    if expected_workdir is None:
        errors.append("expected_workdir is required")
        return
    base = _canonical_path(base_dir)
    expected = _canonical_path(expected_workdir)
    if decision_basis == "baseline_review":
        if base != expected:
            errors.append(
                "baseline_review base_dir must equal the Runtime-managed "
                "optimization workdir"
            )
        return
    if decision_basis != "candidate_comparison":
        if not base.is_relative_to(expected):
            errors.append(
                "base_dir is outside the Runtime-managed optimization workdir"
            )
        return
    run_id = _text(candidate_run_id)
    if not run_id:
        errors.append(
            "candidate_comparison requires a non-empty candidate_run_id"
        )
        return
    required = _canonical_path(expected / "comparisons" / run_id)
    if base != required:
        errors.append(
            "candidate_comparison base_dir must equal "
            "optimization_workdir/comparisons/{candidate_run_id}"
        )


def _simulation_case_dir_from_workdir(
    expected_workdir: str | Path | None,
) -> Path | None:
    """Resolve the owning SimulationCase from its Runtime optimization path."""
    if expected_workdir is None:
        return None
    expected = _canonical_path(expected_workdir)
    if expected.name not in {"optimization", "opt"} or expected.parent.parent.name != "work":
        return None
    return expected.parents[2]


def _load_identity_record(
    directory: Path,
    record_id: Any,
    id_field: str,
    label: str,
    errors: list[str],
) -> dict[str, Any]:
    """Load one persisted lifecycle record without accepting path aliases."""
    normalized_id = _text(record_id)
    if not normalized_id or Path(normalized_id).name != normalized_id:
        errors.append(f"{label} ID is invalid: {record_id!r}")
        return {}
    path = directory / f"{normalized_id}.json"
    try:
        record = load_json(path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"{label} does not exist in lifecycle records: {exc}")
        return {}
    if record.get(id_field) != normalized_id:
        errors.append(f"{label}.{id_field} does not match its filename")
    return record


def _load_external_ref_records(case_dir: Path) -> dict[str, dict[str, Any]]:
    """Load ExternalRef records registered on the current SimulationCase."""
    external_refs_dir = case_dir / "external_refs"
    if not _filesystem_path(external_refs_dir).is_dir():
        return {}
    records: dict[str, dict[str, Any]] = {}
    for path in _filesystem_path(external_refs_dir).glob("*.json"):
        record = load_json(path)
        external_ref_id = _text(record.get("external_ref_id"))
        if external_ref_id:
            records[external_ref_id] = record
    return records


def _source_field(source: dict[str, Any], ref: dict[str, Any], name: str) -> str:
    """Return one external-source field from inline data or ExternalRef metadata."""
    value = _text(source.get(name))
    if value:
        return value
    metadata = ref.get("metadata")
    if isinstance(metadata, dict):
        return _text(metadata.get(name))
    return ""


def _source_list_field(
    source: dict[str, Any],
    ref: dict[str, Any],
    *names: str,
) -> list[str]:
    """Return one list field from inline external_source or ExternalRef metadata."""
    for name in names:
        value = source.get(name)
        if isinstance(value, list):
            return [_text(item) for item in value if _text(item)]
    metadata = ref.get("metadata")
    if isinstance(metadata, dict):
        for name in names:
            value = metadata.get(name)
            if isinstance(value, list):
                return [_text(item) for item in value if _text(item)]
    return []


def _external_source_for(
    role_data: dict[str, Any],
    metric_package: dict[str, Any],
) -> dict[str, Any] | None:
    """Return the ExternalRef-backed source declaration for one role."""
    for owner in (role_data, metric_package):
        source = owner.get("external_source")
        if isinstance(source, dict):
            return source
    return None


def _validate_external_source_identity(
    *,
    role: str,
    role_data: dict[str, Any],
    metric_package: dict[str, Any],
    external_refs: dict[str, dict[str, Any]],
    target_model: Any,
    errors: list[str],
) -> bool:
    """Validate a Baseline/Candidate that intentionally reuses another case."""
    source = _external_source_for(role_data, metric_package)
    if source is None:
        return False

    external_ref_id = _text(source.get("external_ref_id"))
    if not external_ref_id:
        errors.append(f"{role} external_source.external_ref_id is required")
        return True
    ref = external_refs.get(external_ref_id)
    if not isinstance(ref, dict):
        errors.append(f"{role} ExternalRef is not registered: {external_ref_id}")
        return True
    ref_type = _text(ref.get("ref_type"))
    if ref_type and ref_type not in WPAGENT_EXTERNAL_REF_TYPES:
        errors.append(f"{role} ExternalRef.ref_type is not supported: {ref_type}")
    provider = _text(ref.get("provider"))
    if provider and provider.casefold() not in {"wpagent", "local_wpagent"}:
        errors.append(f"{role} ExternalRef.provider must be wpagent")

    run_id = _text(role_data.get("run_id"))
    config_version_id = _text(role_data.get("config_version_id"))
    source_run_id = _source_field(source, ref, "software_run_id")
    source_config_id = _source_field(source, ref, "config_version_id")
    source_case_id = _source_field(source, ref, "source_simulation_case_id")
    if not source_case_id:
        errors.append(f"{role} external_source lacks source_simulation_case_id")
    if source_run_id != run_id:
        errors.append(f"{role} external_source software_run_id does not match")
    if source_config_id != config_version_id:
        errors.append(
            f"{role} external_source config_version_id does not match"
        )
    if metric_package.get("run_id") != run_id:
        errors.append(
            f"{role} metric package run_id does not match external source"
        )
    if metric_package.get("config_version_id") != config_version_id:
        errors.append(
            f"{role} metric package config_version_id does not match "
            "external source"
        )
    source_artifact_ids = metric_package.get("source_artifact_ids")
    if isinstance(source_artifact_ids, list) and source_artifact_ids:
        allowed_artifacts = set(_source_list_field(
            source,
            ref,
            "artifact_ids",
            "output_artifact_ids",
            "source_artifact_ids",
        ))
        missing = [
            artifact_id
            for artifact_id in source_artifact_ids
            if artifact_id not in allowed_artifacts
        ]
        if missing:
            errors.append(
                f"{role} metric package source_artifact_ids are not covered "
                f"by ExternalRef: {missing}"
            )
    target_model_name = _text(target_model)
    source_model = _source_field(source, ref, "software_name")
    if (
        target_model_name
        and source_model
        and source_model.casefold() != target_model_name.casefold()
    ):
        errors.append(
            f"{role} external_source software_name does not match target_model"
        )
    return True


def _validate_run_identity(
    *,
    role: str,
    run_id: Any,
    config_version_id: Any,
    metric_package: dict[str, Any],
    role_data: dict[str, Any],
    case_id: str,
    case_dir: Path,
    artifact_registry: dict[str, Any],
    external_refs: dict[str, dict[str, Any]],
    target_model: Any,
    errors: list[str],
) -> None:
    """Anchor one metric package to persisted run, config, and Artifact data."""
    if _validate_external_source_identity(
        role=role,
        role_data=role_data,
        metric_package=metric_package,
        external_refs=external_refs,
        target_model=target_model,
        errors=errors,
    ):
        return

    run = _load_identity_record(
        case_dir / "software_runs",
        run_id,
        "software_run_id",
        f"{role} SoftwareRun",
        errors,
    )
    config = _load_identity_record(
        case_dir / "config_versions",
        config_version_id,
        "config_version_id",
        f"{role} ConfigVersion",
        errors,
    )
    if not run or not config:
        return
    if run.get("simulation_case_id") != case_id:
        errors.append(f"{role} SoftwareRun belongs to another SimulationCase")
    if config.get("simulation_case_id") != case_id:
        errors.append(f"{role} ConfigVersion belongs to another SimulationCase")
    if run.get("lifecycle_status") != "completed":
        errors.append(f"{role} SoftwareRun is not completed")
    if (
        isinstance(target_model, str)
        and _text(run.get("software_name")).casefold()
        != target_model.casefold()
    ):
        errors.append(
            f"{role} SoftwareRun software_name does not match target_model"
        )
    config_ids = run.get("config_version_ids")
    if (
        not isinstance(config_ids, list)
        or config_version_id not in config_ids
    ):
        errors.append(
            f"{role} ConfigVersion is not bound to the persisted SoftwareRun"
        )
    if metric_package.get("run_id") != run_id:
        errors.append(
            f"{role} metric package run_id does not match persisted SoftwareRun"
        )
    if metric_package.get("config_version_id") != config_version_id:
        errors.append(
            f"{role} metric package config_version_id does not match "
            "persisted ConfigVersion"
        )
    source_ids = metric_package.get("source_artifact_ids")
    if not isinstance(source_ids, list) or not source_ids:
        return
    output_ids = run.get("output_artifact_ids")
    output_ids = output_ids if isinstance(output_ids, list) else []
    for artifact_id in source_ids:
        artifact = artifact_registry.get(artifact_id)
        if not isinstance(artifact, dict):
            errors.append(
                f"{role} source Artifact is not registered: {artifact_id}"
            )
            continue
        if artifact.get("simulation_case_id") != case_id:
            errors.append(
                f"{role} source Artifact belongs to another SimulationCase: "
                f"{artifact_id}"
            )
        if artifact_id not in output_ids:
            errors.append(
                f"{role} source Artifact is not an output of SoftwareRun "
                f"{run_id}: {artifact_id}"
            )


def _validate_lifecycle_identity(
    contract: dict[str, Any],
    experiment: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    decision: dict[str, Any],
    baseline_metrics: dict[str, Any] | None,
    candidate_metrics: dict[str, Any] | None,
    expected_workdir: str | Path | None,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Anchor bundle identities to persisted SimulationCase lifecycle records."""
    case_dir = _simulation_case_dir_from_workdir(expected_workdir)
    if case_dir is None:
        warnings.append(
            "Lifecycle identity anchor skipped outside a canonical Runtime "
            "optimization workdir"
        )
        return
    case_id = _text(contract.get("simulation_case_id"))
    try:
        case = load_json(case_dir / "case.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"Cannot load SimulationCase identity record: {exc}")
        return
    try:
        artifacts = load_json(case_dir / "artifacts" / "registry.json")
    except (OSError, ValueError, json.JSONDecodeError):
        artifacts = {}
    try:
        external_refs = _load_external_ref_records(case_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"Cannot load SimulationCase ExternalRef records: {exc}")
        return
    if case.get("simulation_case_id") != case_id:
        errors.append(
            "evaluation contract SimulationCase does not match Runtime workdir"
        )
    if decision.get("decision_basis") != "candidate_comparison":
        run_id = decision.get("baseline_run_id")
        run = _load_identity_record(
            case_dir / "software_runs",
            run_id,
            "software_run_id",
            "Baseline SoftwareRun",
            errors,
        )
        if run:
            if run.get("simulation_case_id") != case_id:
                errors.append(
                    "Baseline SoftwareRun belongs to another SimulationCase"
                )
            if run.get("lifecycle_status") != "completed":
                errors.append("Baseline SoftwareRun is not completed")
            target_model = contract.get("target_model")
            if (
                isinstance(target_model, str)
                and _text(run.get("software_name")).casefold()
                != target_model.casefold()
            ):
                errors.append(
                    "Baseline SoftwareRun software_name does not match "
                    "target_model"
                )
        return
    if not isinstance(experiment, dict) or not isinstance(evidence, dict):
        return
    if not isinstance(baseline_metrics, dict) or not isinstance(
        candidate_metrics,
        dict,
    ):
        return
    baseline = experiment.get("baseline")
    candidate = experiment.get("candidate")
    if not isinstance(baseline, dict) or not isinstance(candidate, dict):
        return
    identities = {
        "baseline_run_id": (
            baseline.get("run_id"),
            evidence.get("baseline_run_id"),
            decision.get("baseline_run_id"),
            baseline_metrics.get("run_id"),
        ),
        "baseline_config_version_id": (
            baseline.get("config_version_id"),
            evidence.get("baseline_config_version_id"),
            baseline_metrics.get("config_version_id"),
        ),
        "candidate_run_id": (
            candidate.get("run_id"),
            evidence.get("candidate_run_id"),
            decision.get("candidate_run_id"),
            candidate_metrics.get("run_id"),
        ),
        "candidate_config_version_id": (
            candidate.get("config_version_id"),
            evidence.get("candidate_config_version_id"),
            candidate_metrics.get("config_version_id"),
        ),
    }
    for label, values in identities.items():
        normalized = {_text(value) for value in values}
        if "" in normalized or len(normalized) != 1:
            errors.append(
                f"{label} is inconsistent across ExperimentPlan, Evidence, "
                "Decision, and metric packages"
            )
    _validate_run_identity(
        role="Baseline",
        run_id=baseline.get("run_id"),
        config_version_id=baseline.get("config_version_id"),
        metric_package=baseline_metrics,
        role_data=baseline,
        case_id=case_id,
        case_dir=case_dir,
        artifact_registry=artifacts,
        external_refs=external_refs,
        target_model=contract.get("target_model"),
        errors=errors,
    )
    _validate_run_identity(
        role="Candidate",
        run_id=candidate.get("run_id"),
        config_version_id=candidate.get("config_version_id"),
        metric_package=candidate_metrics,
        role_data=candidate,
        case_id=case_id,
        case_dir=case_dir,
        artifact_registry=artifacts,
        external_refs=external_refs,
        target_model=contract.get("target_model"),
        errors=errors,
    )


def _validate_hypotheses(
    hypotheses: dict[str, Any],
    contract_id: str,
    *,
    require_selected: bool,
    selected_id: str | None,
    errors: list[str],
) -> set[str]:
    """Validate hypothesis cards and return their IDs."""
    if hypotheses.get("contract_id") != contract_id:
        errors.append(
            "hypothesis_cards.contract_id does not match contract"
        )
    cards = hypotheses.get("hypotheses")
    if not isinstance(cards, list):
        errors.append("hypothesis_cards.hypotheses must be an array")
        return set()
    ids: set[str] = set()
    for index, card in enumerate(cards):
        if not isinstance(card, dict):
            errors.append(f"hypotheses[{index}] must be an object")
            continue
        hypothesis_id = _text(card.get("hypothesis_id"))
        if not hypothesis_id:
            errors.append(
                f"hypotheses[{index}].hypothesis_id must be non-empty"
            )
        elif hypothesis_id in ids:
            errors.append(f"duplicate hypothesis_id: {hypothesis_id}")
        ids.add(hypothesis_id)
        for field in (
            "problem",
            "physical_mechanism",
            "expected_response",
            "falsification_condition",
        ):
            if not _text(card.get(field)):
                errors.append(
                    f"hypotheses[{index}].{field} must be non-empty"
                )
        evidence_ids = card.get("evidence_artifact_ids")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            errors.append(
                f"hypotheses[{index}].evidence_artifact_ids "
                "must contain traceable evidence"
            )
    if require_selected and selected_id not in ids:
        errors.append(
            "experiment_plan.hypothesis_id does not reference a hypothesis"
        )
    return ids


def _resolve_scripts(
    script_paths: Any,
    base_dir: Path,
    allowed_root: Path,
    errors: list[str],
) -> dict[str, Path]:
    """Validate reproducible script paths inside the optimization workdir."""
    if not isinstance(script_paths, list):
        errors.append("optimization_decision.script_paths must be an array")
        return {}
    resolved: dict[str, Path] = {}
    base = _canonical_path(base_dir)
    allowed = _canonical_path(allowed_root)
    for raw_path in script_paths:
        if not _text(raw_path):
            errors.append("script_paths entries must be non-empty")
            continue
        path = Path(raw_path)
        if not path.is_absolute():
            path = base / path
        path = _canonical_path(path)
        if not path.is_relative_to(allowed):
            errors.append(
                "executed script is outside Runtime-managed optimization "
                "work directory: "
                f"{path}"
            )
        elif not _filesystem_path(path).is_file():
            errors.append(f"executed script does not exist: {path}")
        else:
            resolved[path.name] = path
    return resolved


def _validate_decision_common(
    contract: dict[str, Any],
    decision: dict[str, Any],
    errors: list[str],
) -> None:
    """Validate decision fields shared by both closure branches."""
    if decision.get("contract_id") != contract.get("contract_id"):
        errors.append(
            "optimization_decision.contract_id does not match contract"
        )
    if decision.get("simulation_case_id") != contract.get(
        "simulation_case_id"
    ):
        errors.append(
            "optimization_decision.simulation_case_id does not match contract"
        )
    if decision.get("decision_basis") not in DECISION_BASES:
        errors.append(
            "optimization_decision.decision_basis must be "
            "candidate_comparison or baseline_review; evidence_status values "
            "such as supported or inconclusive are not decision_basis values"
        )
    if decision.get("decision") not in DECISIONS:
        errors.append(
            f"invalid optimization decision: {decision.get('decision')}"
        )
    if not _text(decision.get("scientific_conclusion")):
        errors.append(
            "optimization_decision.scientific_conclusion must be non-empty"
        )
    if not isinstance(decision.get("limitations"), list):
        errors.append(
            "optimization_decision.limitations must be an array"
        )


def _validate_baseline_review(
    contract: dict[str, Any],
    decision: dict[str, Any],
    messages: list[dict[str, Any]] | None,
    errors: list[str],
) -> bool:
    """Validate closure when the user keeps the current Baseline."""
    selected = decision.get("decision")
    if selected not in {
        "keep_baseline",
        "request_more_evidence",
        "request_user_decision",
    }:
        errors.append(
            "baseline_review decision must be keep_baseline, "
            "request_more_evidence, or request_user_decision"
        )
    if not _text(decision.get("baseline_run_id")):
        errors.append(
            "baseline_review requires a non-empty baseline_run_id"
        )
    review_ids = decision.get("baseline_review_artifact_ids")
    if not isinstance(review_ids, list) or not review_ids:
        errors.append(
            "baseline_review_artifact_ids must contain review evidence"
        )
    if selected == "keep_baseline":
        _validate_confirmation(
            decision.get("user_confirmation"),
            messages,
            expected_scope="optimization_decision",
            expected_action="keep_baseline",
            prefix="optimization_decision.user_confirmation",
            errors=errors,
        )
    elif selected == "request_user_decision":
        _validate_pending_user_decision(decision, errors)
    return not errors and selected == "keep_baseline"


def _validate_candidate_comparison(
    contract: dict[str, Any],
    hypotheses: dict[str, Any],
    experiment: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    decision: dict[str, Any],
    baseline_metrics: dict[str, Any] | None,
    candidate_metrics: dict[str, Any] | None,
    scripts: dict[str, Path],
    messages: list[dict[str, Any]] | None,
    errors: list[str],
    warnings: list[str],
) -> bool:
    """Validate full Candidate execution, evidence, and final decision."""
    if experiment is None:
        errors.append("candidate_comparison requires experiment_plan")
        experiment = {}
    if evidence is None:
        errors.append("candidate_comparison requires optimization_evidence")
        evidence = {}
    if baseline_metrics is None:
        errors.append("candidate_comparison requires Baseline metric package")
        baseline_metrics = {}
    if candidate_metrics is None:
        errors.append("candidate_comparison requires Candidate metric package")
        candidate_metrics = {}

    contract_id = contract.get("contract_id")
    case_id = contract.get("simulation_case_id")
    if experiment.get("contract_id") != contract_id:
        errors.append("experiment_plan.contract_id does not match contract")
    if evidence.get("contract_id") != contract_id:
        errors.append("optimization_evidence.contract_id does not match contract")
    if evidence.get("simulation_case_id") != case_id:
        errors.append(
            "optimization_evidence.simulation_case_id does not match contract"
        )
    if evidence.get("contract_sha256") != _json_hash(contract):
        errors.append(
            "evaluation contract changed after evidence generation"
        )

    _validate_hypotheses(
        hypotheses,
        contract_id,
        require_selected=True,
        selected_id=experiment.get("hypothesis_id"),
        errors=errors,
    )
    expected_scope, expected_action = _candidate_confirmation_expectation(
        experiment
    )
    _validate_confirmation(
        experiment.get("user_confirmation"),
        messages,
        expected_scope=expected_scope,
        expected_action=expected_action,
        prefix="experiment_plan.user_confirmation",
        errors=errors,
    )

    baseline = experiment.get("baseline")
    candidate = experiment.get("candidate")
    if not isinstance(baseline, dict):
        errors.append("experiment_plan.baseline must be an object")
        baseline = {}
    if not isinstance(candidate, dict):
        errors.append("experiment_plan.candidate must be an object")
        candidate = {}
    for prefix, value, expected in (
        (
            "evidence.baseline_run_id",
            evidence.get("baseline_run_id"),
            baseline.get("run_id"),
        ),
        (
            "evidence.baseline_config_version_id",
            evidence.get("baseline_config_version_id"),
            baseline.get("config_version_id"),
        ),
        (
            "evidence.candidate_run_id",
            evidence.get("candidate_run_id"),
            candidate.get("run_id"),
        ),
        (
            "evidence.candidate_config_version_id",
            evidence.get("candidate_config_version_id"),
            candidate.get("config_version_id"),
        ),
    ):
        if not expected or value != expected:
            errors.append(f"{prefix} does not match experiment plan")

    for package_name, metric_package, planned in (
        ("baseline", baseline_metrics, baseline),
        ("candidate", candidate_metrics, candidate),
    ):
        for field in ("run_id", "config_version_id"):
            if metric_package.get(field) != planned.get(field):
                errors.append(
                    f"{package_name} metric package {field} does not match "
                    "experiment plan"
                )

    if decision.get("evidence_id") != evidence.get("evidence_id"):
        errors.append(
            "optimization_decision.evidence_id does not match evidence"
        )
    for field in (
        "baseline_run_id",
        "candidate_run_id",
        "evidence_status",
        "evidence_scope",
    ):
        if decision.get(field) != evidence.get(field):
            errors.append(
                f"optimization_decision.{field} does not match evidence"
            )

    evidence_status = evidence.get("evidence_status")
    selected_decision = decision.get("decision")
    if selected_decision not in ALLOWED_DECISIONS.get(
        evidence_status,
        set(),
    ):
        errors.append(
            f"decision {selected_decision} is inconsistent with "
            f"evidence_status {evidence_status}"
        )
    if (
        selected_decision == "accept_candidate"
        and not evidence.get("acceptance_eligible")
    ):
        errors.append(
            "Candidate cannot be accepted because evidence is not "
            "acceptance-eligible"
        )

    decision_limitations = decision.get("limitations")
    if isinstance(decision_limitations, list):
        missing = [
            item
            for item in evidence.get("limitations", [])
            if item not in decision_limitations
        ]
        if missing:
            errors.append(
                "optimization_decision omits evidence limitations: "
                f"{missing}"
            )

    generator = evidence.get("generator")
    if not isinstance(generator, dict):
        errors.append("optimization_evidence.generator must be an object")
        generator = {}
    required_scripts = {
        "candidate_comparison.py": generator.get("script_sha256"),
        "validate_contract.py": generator.get("validator_sha256"),
    }
    for name, expected_hash in required_scripts.items():
        script = scripts.get(name)
        if script is None:
            errors.append(f"script_paths must include {name}")
        elif _script_hash(script) != expected_hash:
            errors.append(f"{name} hash does not match evidence")

    input_packages = evidence.get("input_packages")
    if not isinstance(input_packages, dict):
        errors.append("optimization_evidence.input_packages must be an object")
    else:
        for package_name in ("baseline", "candidate"):
            package = input_packages.get(package_name)
            if not isinstance(package, dict):
                errors.append(
                    f"input_packages.{package_name} must be an object"
                )
                continue
            if not package.get("source_artifact_ids"):
                errors.append(
                    f"input_packages.{package_name} lacks source Artifact IDs"
                )
            package_generator = package.get("generator")
            if (
                isinstance(package_generator, dict)
                and package_generator.get("type") == "tool"
                and package_generator.get("name") in GENERIC_EXECUTORS
            ):
                errors.append(
                    f"input_packages.{package_name} identifies generic "
                    f"executor {package_generator.get('name')} as a metric "
                    "tool; persist the metric generator as a script"
                )
            if (
                isinstance(package_generator, dict)
                and package_generator.get("type") == "script"
            ):
                name = package_generator.get("name")
                script = scripts.get(name)
                if script is None:
                    errors.append(
                        f"script_paths must include metric generator {name}"
                    )
                elif _script_hash(script) != package_generator.get(
                    "script_sha256"
                ):
                    errors.append(
                        f"metric generator {name} hash does not match "
                        f"{package_name} package"
                    )
        metric_packages = {
            "baseline": baseline_metrics,
            "candidate": candidate_metrics,
        }
        for package_name, metric_package in metric_packages.items():
            recorded = input_packages.get(package_name)
            expected_hash = (
                recorded.get("package_sha256")
                if isinstance(recorded, dict)
                else None
            )
            if _json_hash(metric_package) != expected_hash:
                errors.append(
                    f"{package_name} metric package changed after "
                    "evidence generation"
                )

    if evidence_status == "supported" and not evidence.get(
        "acceptance_eligible"
    ):
        warnings.append(
            "Evidence supports a limited response, but the contract does "
            "not permit Candidate acceptance yet"
        )

    terminal_decisions = {
        "accept_candidate",
        "keep_baseline",
        "continue_iteration",
    }
    if selected_decision in terminal_decisions:
        _validate_confirmation(
            decision.get("user_confirmation"),
            messages,
            expected_scope="optimization_decision",
            expected_action=selected_decision,
            prefix="optimization_decision.user_confirmation",
            errors=errors,
        )
    if (
        selected_decision == "continue_iteration"
        and not decision.get("next_workflow_step_ids")
    ):
        errors.append(
            "continue_iteration requires next_workflow_step_ids"
        )
    if selected_decision == "request_user_decision":
        _validate_pending_user_decision(decision, errors)
    return not errors and selected_decision in terminal_decisions


def validate_bundle(
    contract: dict[str, Any],
    hypotheses: dict[str, Any],
    experiment: dict[str, Any] | None,
    evidence: dict[str, Any] | None,
    decision: dict[str, Any],
    *,
    baseline_metrics: dict[str, Any] | None = None,
    candidate_metrics: dict[str, Any] | None = None,
    messages: list[dict[str, Any]] | None = None,
    base_dir: str | Path = ".",
    expected_workdir: str | Path | None = None,
) -> dict[str, Any]:
    """Validate one of the two legal optimization closure branches."""
    errors: list[str] = []
    warnings: list[str] = []
    if contract.get("status") != "frozen":
        errors.append("evaluation contract is not frozen")
    _validate_managed_workdir(
        Path(base_dir),
        expected_workdir,
        decision_basis=decision.get("decision_basis"),
        candidate_run_id=decision.get("candidate_run_id"),
        errors=errors,
    )
    _validate_decision_common(contract, decision, errors)
    allowed_script_root = (
        Path(expected_workdir)
        if expected_workdir is not None
        else Path(base_dir)
    )
    scripts = _resolve_scripts(
        decision.get("script_paths", []),
        Path(base_dir),
        allowed_script_root,
        errors,
    )

    basis = decision.get("decision_basis")
    expected_documents = {
        "evaluation_contract": contract,
        "hypothesis_cards": hypotheses,
        "optimization_decision": decision,
    }
    if basis == "candidate_comparison":
        if experiment is not None:
            expected_documents["experiment_plan"] = experiment
        if evidence is not None:
            expected_documents["optimization_evidence"] = evidence
        if baseline_metrics is not None:
            expected_documents["baseline_metrics"] = baseline_metrics
        if candidate_metrics is not None:
            expected_documents["candidate_metrics"] = candidate_metrics
    _validate_utf8_documents(
        decision,
        expected_documents,
        Path(base_dir),
        errors,
    )
    _validate_lifecycle_identity(
        contract,
        experiment,
        evidence,
        decision,
        baseline_metrics,
        candidate_metrics,
        expected_workdir,
        errors,
        warnings,
    )
    if basis == "baseline_review":
        _validate_hypotheses(
            hypotheses,
            contract.get("contract_id"),
            require_selected=False,
            selected_id=None,
            errors=errors,
        )
        completion_allowed = _validate_baseline_review(
            contract,
            decision,
            messages,
            errors,
        )
    elif basis == "candidate_comparison":
        completion_allowed = _validate_candidate_comparison(
            contract,
            hypotheses,
            experiment,
            evidence,
            decision,
            baseline_metrics,
            candidate_metrics,
            scripts,
            messages,
            errors,
            warnings,
        )
    else:
        completion_allowed = False

    return {
        "validation_type": "optimization_bundle",
        "decision_basis": basis,
        "contract_id": contract.get("contract_id"),
        "evidence_id": evidence.get("evidence_id") if evidence else None,
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "completion_allowed": not errors and completion_allowed,
    }


def load_bundle_directory(
    bundle_dir: str | Path,
) -> dict[str, dict[str, Any] | None]:
    """Load one canonical Baseline review or Candidate comparison directory."""
    root = Path(bundle_dir)
    contract = load_json(root / "evaluation_contract.json")
    hypotheses = load_json(root / "hypothesis_cards.json")
    decision = load_json(root / "optimization_decision.json")
    if decision.get("decision_basis") == "candidate_comparison":
        return {
            "contract": contract,
            "hypotheses": hypotheses,
            "experiment": load_json(root / "experiment_plan.json"),
            "evidence": load_json(root / "optimization_evidence.json"),
            "decision": decision,
            "baseline_metrics": load_json(
                root / "metric_package_baseline.json"
            ),
            "candidate_metrics": load_json(
                root / "metric_package_candidate.json"
            ),
        }
    return {
        "contract": contract,
        "hypotheses": hypotheses,
        "experiment": None,
        "evidence": None,
        "decision": decision,
        "baseline_metrics": None,
        "candidate_metrics": None,
    }


def main() -> None:
    """Validate a baseline-review or Candidate-comparison bundle."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle-dir", required=True)
    parser.add_argument("--messages", required=True)
    parser.add_argument("--expected-workdir", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()

    bundle_dir = Path(args.bundle_dir)
    bundle = load_bundle_directory(bundle_dir)
    report = validate_bundle(
        bundle["contract"],
        bundle["hypotheses"],
        bundle["experiment"],
        bundle["evidence"],
        bundle["decision"],
        baseline_metrics=bundle["baseline_metrics"],
        candidate_metrics=bundle["candidate_metrics"],
        messages=load_json_array(args.messages),
        base_dir=bundle_dir,
        expected_workdir=args.expected_workdir,
    )
    output = (
        Path(args.output)
        if args.output
        else bundle_dir / "bundle_validation.json"
    )
    write_json(output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
