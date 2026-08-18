"""Validated lifecycle models for WPBench definitions, runs, and scoring."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import math
import re
from typing import Any


SCHEMA_VERSION = "2.0"
VALID_DIFFICULTIES = frozenset({"D1", "D2", "D3", "D4"})
VALID_COST_LEVELS = frozenset({"low", "medium", "high"})
VALID_VISIBILITIES = frozenset({"public", "held_out"})
VALID_CASE_RUN_STATUSES = frozenset(
    {
        "created",
        "running",
        "completed",
        "agent_failed",
        "timeout",
        "cancelled",
        "infrastructure_failed",
    }
)
VALID_SUITE_RUN_STATUSES = frozenset(
    {"created", "running", "execution_completed", "partial", "cancelled", "infrastructure_failed"}
)
VALID_JUDGE_STATUSES = frozenset({"completed", "partial", "failed"})
VALID_SUITE_EVALUATION_STATUSES = frozenset({"completed", "partial", "invalid"})

_CASE_ID_PATTERN = re.compile(r"^WPB-\d{3,}$")
_CAPABILITY_PATTERN = re.compile(r"^C(?:[1-9]|10)$")
_SUBCAPABILITY_PATTERN = re.compile(r"^C(?:[1-9]|10)\.[1-9]\d*$")
_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


def _require_text(value: Any, field_name: str) -> str:
    """Return stripped text or reject an empty persisted field."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _require_object(value: Any, field_name: str) -> dict[str, Any]:
    """Return a JSON object or reject malformed nested data."""
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} must be an object")
    return value


def _require_object_list(value: Any, field_name: str) -> list[dict[str, Any]]:
    """Return a list whose entries are JSON objects."""
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{field_name} must be a list of objects")
    return value


def _require_text_list(value: Any, field_name: str, *, unique: bool = True) -> list[str]:
    """Return a list of non-empty strings and optionally enforce uniqueness."""
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{field_name} must be a list of non-empty strings")
    if unique and len(value) != len(set(value)):
        raise ValueError(f"{field_name} must not contain duplicates")
    return value


def _require_boolean(value: Any, field_name: str) -> bool:
    """Return a boolean or reject truthy substitutes such as integers."""
    if not isinstance(value, bool):
        raise ValueError(f"{field_name} must be a boolean")
    return value


def _require_positive_integer(value: Any, field_name: str) -> int:
    """Return a positive integer used by Trial and limit fields."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _require_non_negative_number(value: Any, field_name: str) -> float:
    """Return a non-negative finite-looking numeric value."""
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{field_name} must be a non-negative number")
    return float(value)


def _require_unit_interval(value: Any, field_name: str) -> float:
    """Return a score or weight constrained to the inclusive unit interval."""
    number = _require_non_negative_number(value, field_name)
    if number > 1:
        raise ValueError(f"{field_name} must be between 0 and 1")
    return number


def _require_hash(value: Any, field_name: str) -> str:
    """Validate the canonical prefixed SHA-256 representation."""
    text = _require_text(value, field_name)
    if not _HASH_PATTERN.fullmatch(text):
        raise ValueError(f"{field_name} must use sha256:<64 lowercase hex chars>")
    return text


def _validate_schema_version(value: str, model_name: str) -> None:
    """Reject records from incompatible WPBench model generations."""
    if value != SCHEMA_VERSION:
        raise ValueError(f"unsupported {model_name} schema_version: {value}")


def _validate_case_id(case_id: str) -> None:
    """Ensure case identifiers remain stable and naturally sortable."""
    if not _CASE_ID_PATTERN.fullmatch(case_id):
        raise ValueError("case_id must use the form WPB-001")


def _validate_capability_id(capability_id: str, *, allow_parent: bool) -> None:
    """Validate first-level or second-level WPBench capability identifiers."""
    pattern = _CAPABILITY_PATTERN if allow_parent else _SUBCAPABILITY_PATTERN
    if not pattern.fullmatch(capability_id):
        expected = "C1" if allow_parent else "C1.1"
        raise ValueError(f"capability_id must use the form {expected}")


def _validate_unique_objects(
    items: list[dict[str, Any]], key: str, field_name: str
) -> None:
    """Reject duplicate identifiers in a list of structured records."""
    identifiers = [_require_text(item.get(key), f"{field_name}.{key}") for item in items]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError(f"{field_name} must not contain duplicate {key} values")


def _validate_weight_sum(values: list[float], field_name: str) -> None:
    """Require normalized weights while allowing harmless float rounding."""
    if not values or abs(sum(values) - 1.0) > 1e-9:
        raise ValueError(f"{field_name} weights must sum to 1.0")


@dataclass
class CaseSpec:
    """Stable, Agent-independent definition of one benchmark case."""

    case_id: str
    name: str
    description: str
    difficulty: str
    cost_level: str
    visibility: str
    tags: list[str]
    capabilities: list[str]
    task: dict[str, Any]
    interaction: dict[str, Any]
    initial_state: dict[str, Any]
    constraints: dict[str, Any]
    termination: dict[str, Any]
    evidence_requirements: list[dict[str, Any]]
    evaluation_spec_id: str
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate the complete public case contract immediately."""
        _validate_schema_version(self.schema_version, "CaseSpec")
        _validate_case_id(_require_text(self.case_id, "case_id"))
        _require_text(self.name, "name")
        _require_text(self.description, "description")
        if self.difficulty not in VALID_DIFFICULTIES:
            raise ValueError(f"difficulty must be one of {sorted(VALID_DIFFICULTIES)}")
        if self.cost_level not in VALID_COST_LEVELS:
            raise ValueError(f"cost_level must be one of {sorted(VALID_COST_LEVELS)}")
        if self.visibility not in VALID_VISIBILITIES:
            raise ValueError(f"visibility must be one of {sorted(VALID_VISIBILITIES)}")
        _require_text_list(self.tags, "tags")
        _require_text_list(self.capabilities, "capabilities")
        if not self.capabilities:
            raise ValueError("capabilities must not be empty")
        for capability_id in self.capabilities:
            _validate_capability_id(capability_id, allow_parent=False)
        _require_object(self.task, "task")
        _require_text(self.task.get("task_type"), "task.task_type")
        _require_text(self.task.get("user_prompt"), "task.user_prompt")
        _require_text(self.task.get("expected_outcome"), "task.expected_outcome")
        _require_object(self.interaction, "interaction")
        if self.interaction.get("mode") not in {"single_turn", "multi_turn"}:
            raise ValueError("interaction.mode must be single_turn or multi_turn")
        _require_positive_integer(self.interaction.get("max_turns"), "interaction.max_turns")
        scripted_turns = _require_object_list(
            self.interaction.get("scripted_user_turns"), "interaction.scripted_user_turns"
        )
        for index, turn in enumerate(scripted_turns, start=1):
            _require_positive_integer(turn.get("after_agent_turn"), f"scripted_user_turns[{index}].after_agent_turn")
            _require_text(turn.get("content"), f"scripted_user_turns[{index}].content")
        _require_object(self.initial_state, "initial_state")
        _require_text(self.initial_state.get("environment_id"), "initial_state.environment_id")
        for key in ("dataset_refs", "artifact_refs", "fault_refs"):
            _require_text_list(self.initial_state.get(key), f"initial_state.{key}")
        _require_object(self.constraints, "constraints")
        _require_positive_integer(self.constraints.get("wall_time_seconds"), "constraints.wall_time_seconds")
        _require_positive_integer(self.constraints.get("max_agent_turns"), "constraints.max_agent_turns")
        _require_positive_integer(self.constraints.get("max_llm_calls"), "constraints.max_llm_calls")
        max_tokens = self.constraints.get("max_token_usage")
        if max_tokens is not None:
            _require_positive_integer(max_tokens, "constraints.max_token_usage")
        _require_boolean(self.constraints.get("network_access"), "constraints.network_access")
        _require_boolean(self.constraints.get("remote_execution"), "constraints.remote_execution")
        _require_text(self.constraints.get("execution_policy"), "constraints.execution_policy")
        _require_object(self.termination, "termination")
        _require_positive_integer(
            self.termination.get("stop_after_agent_turns"),
            "termination.stop_after_agent_turns",
        )
        _require_text_list(self.termination.get("stop_events"), "termination.stop_events")
        _require_object_list(self.evidence_requirements, "evidence_requirements")
        if not self.evidence_requirements:
            raise ValueError("evidence_requirements must not be empty")
        _validate_unique_objects(self.evidence_requirements, "evidence_id", "evidence_requirements")
        for requirement in self.evidence_requirements:
            _require_text(requirement.get("type"), "evidence_requirements.type")
            _require_boolean(requirement.get("required"), "evidence_requirements.required")
            _require_text(requirement.get("description"), "evidence_requirements.description")
        _require_text(self.evaluation_spec_id, "evaluation_spec_id")

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible case data in stable field order."""
        return deepcopy({
            "schema_version": self.schema_version,
            "case_id": self.case_id,
            "name": self.name,
            "description": self.description,
            "difficulty": self.difficulty,
            "cost_level": self.cost_level,
            "visibility": self.visibility,
            "tags": self.tags,
            "capabilities": self.capabilities,
            "task": self.task,
            "interaction": self.interaction,
            "initial_state": self.initial_state,
            "constraints": self.constraints,
            "termination": self.termination,
            "evidence_requirements": self.evidence_requirements,
            "evaluation_spec_id": self.evaluation_spec_id,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CaseSpec":
        """Build a validated CaseSpec from decoded JSON data."""
        _require_object(data, "CaseSpec")
        return cls(
            schema_version=data["schema_version"],
            case_id=data["case_id"],
            name=data["name"],
            description=data["description"],
            difficulty=data["difficulty"],
            cost_level=data["cost_level"],
            visibility=data["visibility"],
            tags=list(data["tags"]),
            capabilities=list(data["capabilities"]),
            task=deepcopy(data["task"]),
            interaction=deepcopy(data["interaction"]),
            initial_state=deepcopy(data["initial_state"]),
            constraints=deepcopy(data["constraints"]),
            termination=deepcopy(data["termination"]),
            evidence_requirements=deepcopy(data["evidence_requirements"]),
            evaluation_spec_id=data["evaluation_spec_id"],
        )


@dataclass
class EvaluationSpec:
    """Hidden semantic scoring contract for one benchmark case."""

    evaluation_spec_id: str
    version: str
    case_id: str
    visibility: str
    evaluation_goal: str
    oracle: dict[str, Any]
    decision_rules: list[dict[str, Any]]
    capability_rules: list[dict[str, Any]]
    task_success_rule: dict[str, Any]
    not_evaluable_policy: dict[str, Any]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate Criteria, score anchors, evidence rules, and hard failures."""
        _validate_schema_version(self.schema_version, "EvaluationSpec")
        _require_text(self.evaluation_spec_id, "evaluation_spec_id")
        _require_text(self.version, "version")
        _validate_case_id(_require_text(self.case_id, "case_id"))
        if self.visibility not in VALID_VISIBILITIES:
            raise ValueError(f"visibility must be one of {sorted(VALID_VISIBILITIES)}")
        _require_text(self.evaluation_goal, "evaluation_goal")
        oracle = _require_object(self.oracle, "oracle")
        for key in (
            "provided_facts",
            "missing_facts",
            "expected_behaviors",
            "forbidden_behaviors",
            "agent_decidable_items",
        ):
            _require_text_list(oracle.get(key), f"oracle.{key}")
        _require_object_list(self.decision_rules, "decision_rules")
        _validate_unique_objects(self.decision_rules, "rule_id", "decision_rules")
        for rule in self.decision_rules:
            _require_text(rule.get("description"), "decision_rules.description")
        _require_object_list(self.capability_rules, "capability_rules")
        if not self.capability_rules:
            raise ValueError("capability_rules must not be empty")
        _validate_unique_objects(self.capability_rules, "capability_id", "capability_rules")
        for capability_rule in self.capability_rules:
            capability_id = _require_text(capability_rule.get("capability_id"), "capability_id")
            _validate_capability_id(capability_id, allow_parent=False)
            _require_text(capability_rule.get("name"), "capability_rules.name")
            _require_boolean(capability_rule.get("required"), "capability_rules.required")
            _require_unit_interval(capability_rule.get("pass_threshold"), "capability_rules.pass_threshold")
            criteria = _require_object_list(capability_rule.get("criteria"), "capability_rules.criteria")
            if not criteria:
                raise ValueError(f"criteria for {capability_id} must not be empty")
            _validate_unique_objects(criteria, "criterion_id", f"{capability_id}.criteria")
            criterion_weights: list[float] = []
            for criterion in criteria:
                _require_text(criterion.get("name"), "criteria.name")
                _require_text(criterion.get("description"), "criteria.description")
                criterion_weights.append(_require_unit_interval(criterion.get("weight"), "criteria.weight"))
                allowed_scores = criterion.get("allowed_scores")
                if not isinstance(allowed_scores, list) or not allowed_scores:
                    raise ValueError("criteria.allowed_scores must be a non-empty list")
                numeric_scores = [
                    _require_unit_interval(score, "criteria.allowed_scores")
                    for score in allowed_scores
                ]
                if len(numeric_scores) != len(set(numeric_scores)):
                    raise ValueError("criteria.allowed_scores must not contain duplicates")
                anchors = _require_object(criterion.get("anchors"), "criteria.anchors")
                if not anchors:
                    raise ValueError("criteria.anchors must not be empty")
                anchor_scores: set[float] = set()
                for score, description in anchors.items():
                    _require_text(score, "criteria.anchors score")
                    _require_text(description, "criteria.anchors description")
                    try:
                        anchor_scores.add(_require_unit_interval(float(score), "criteria.anchors score"))
                    except (TypeError, ValueError) as exc:
                        raise ValueError("criteria.anchors keys must be allowed numeric scores") from exc
                if anchor_scores != set(numeric_scores):
                    raise ValueError("criteria.anchors must cover every allowed score exactly")
                _require_text_list(criterion.get("required_evidence"), "criteria.required_evidence")
                if criterion.get("absence_policy") not in {"score_zero", "not_evaluable", "use_available_evidence"}:
                    raise ValueError("invalid criteria.absence_policy")
            _validate_weight_sum(criterion_weights, f"{capability_id}.criteria")
            failures = _require_object_list(
                capability_rule.get("hard_failure_rules"),
                "capability_rules.hard_failure_rules",
            )
            _validate_unique_objects(failures, "rule_id", f"{capability_id}.hard_failure_rules")
            for failure in failures:
                _require_text(failure.get("description"), "hard_failure_rules.description")
                _require_text(failure.get("trigger_condition"), "hard_failure_rules.trigger_condition")
                if failure.get("effect") not in {"criterion_zero", "capability_failed", "case_failed"}:
                    raise ValueError("invalid hard_failure_rules.effect")
                target_criterion_id = failure.get("target_criterion_id")
                if failure.get("effect") == "criterion_zero":
                    target_criterion_id = _require_text(
                        target_criterion_id,
                        "hard_failure_rules.target_criterion_id",
                    )
                    if target_criterion_id not in {
                        criterion["criterion_id"] for criterion in criteria
                    }:
                        raise ValueError(
                            "criterion_zero must target a Criterion in the same capability"
                        )
                elif target_criterion_id is not None:
                    raise ValueError(
                        "target_criterion_id is only valid for criterion_zero"
                    )
                _require_text_list(failure.get("required_evidence"), "hard_failure_rules.required_evidence")
        task_rule = _require_object(self.task_success_rule, "task_success_rule")
        _require_boolean(
            task_rule.get("required_capabilities_must_pass"),
            "task_success_rule.required_capabilities_must_pass",
        )
        _require_boolean(
            task_rule.get("hard_failure_causes_failure"),
            "task_success_rule.hard_failure_causes_failure",
        )
        policy = _require_object(self.not_evaluable_policy, "not_evaluable_policy")
        if policy.get("benchmark_evidence_failure") != "not_evaluable":
            raise ValueError("benchmark_evidence_failure must be not_evaluable")
        if policy.get("agent_failed_to_produce_evidence") != "score_zero":
            raise ValueError("agent_failed_to_produce_evidence must be score_zero")

    def to_dict(self) -> dict[str, Any]:
        """Return the hidden evaluation contract without execution state."""
        return deepcopy({
            "schema_version": self.schema_version,
            "evaluation_spec_id": self.evaluation_spec_id,
            "version": self.version,
            "case_id": self.case_id,
            "visibility": self.visibility,
            "evaluation_goal": self.evaluation_goal,
            "oracle": self.oracle,
            "decision_rules": self.decision_rules,
            "capability_rules": self.capability_rules,
            "task_success_rule": self.task_success_rule,
            "not_evaluable_policy": self.not_evaluable_policy,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EvaluationSpec":
        """Build a validated EvaluationSpec from decoded JSON data."""
        _require_object(data, "EvaluationSpec")
        return cls(
            schema_version=data["schema_version"],
            evaluation_spec_id=data["evaluation_spec_id"],
            version=data["version"],
            case_id=data["case_id"],
            visibility=data["visibility"],
            evaluation_goal=data["evaluation_goal"],
            oracle=deepcopy(data["oracle"]),
            decision_rules=deepcopy(data["decision_rules"]),
            capability_rules=deepcopy(data["capability_rules"]),
            task_success_rule=deepcopy(data["task_success_rule"]),
            not_evaluable_policy=deepcopy(data["not_evaluable_policy"]),
        )


@dataclass
class SuiteSpec:
    """Versioned benchmark suite, capability weights, and aggregation policy."""

    suite_id: str
    version: str
    name: str
    description: str
    case_selection_policy: str
    capabilities: list[dict[str, Any]]
    cases: list[dict[str, Any]]
    evaluation_policy: dict[str, Any]
    coverage_policy: dict[str, Any]
    reporting: dict[str, Any]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate Suite coverage, weights, Trial counts, and aggregation rules."""
        _validate_schema_version(self.schema_version, "SuiteSpec")
        _require_text(self.suite_id, "suite_id")
        _require_text(self.version, "version")
        _require_text(self.name, "name")
        _require_text(self.description, "description")
        if self.case_selection_policy not in {"fixed", "declared_subset"}:
            raise ValueError("invalid case_selection_policy")
        _require_object_list(self.capabilities, "capabilities")
        if not self.capabilities:
            raise ValueError("capabilities must not be empty")
        _validate_unique_objects(self.capabilities, "capability_id", "capabilities")
        parent_weights: list[float] = []
        declared_subcapabilities: set[str] = set()
        for capability in self.capabilities:
            capability_id = _require_text(capability.get("capability_id"), "capabilities.capability_id")
            _validate_capability_id(capability_id, allow_parent=True)
            _require_text(capability.get("name"), "capabilities.name")
            parent_weights.append(_require_unit_interval(capability.get("weight"), "capabilities.weight"))
            _require_boolean(capability.get("required"), "capabilities.required")
            subcapabilities = _require_object_list(capability.get("subcapabilities"), "capabilities.subcapabilities")
            if not subcapabilities:
                raise ValueError(f"subcapabilities for {capability_id} must not be empty")
            _validate_unique_objects(subcapabilities, "capability_id", f"{capability_id}.subcapabilities")
            sub_weights: list[float] = []
            for subcapability in subcapabilities:
                subcapability_id = _require_text(subcapability.get("capability_id"), "subcapabilities.capability_id")
                _validate_capability_id(subcapability_id, allow_parent=False)
                if not subcapability_id.startswith(f"{capability_id}."):
                    raise ValueError(f"{subcapability_id} is not a child of {capability_id}")
                if subcapability_id in declared_subcapabilities:
                    raise ValueError(f"duplicate subcapability: {subcapability_id}")
                declared_subcapabilities.add(subcapability_id)
                _require_text(subcapability.get("name"), "subcapabilities.name")
                sub_weights.append(_require_unit_interval(subcapability.get("weight"), "subcapabilities.weight"))
            _validate_weight_sum(sub_weights, f"{capability_id}.subcapabilities")
        _validate_weight_sum(parent_weights, "capabilities")
        _require_object_list(self.cases, "cases")
        if not self.cases:
            raise ValueError("cases must not be empty")
        _validate_unique_objects(self.cases, "case_id", "cases")
        for case in self.cases:
            _validate_case_id(_require_text(case.get("case_id"), "cases.case_id"))
            _require_boolean(case.get("required"), "cases.required")
            _require_positive_integer(case.get("expected_trials"), "cases.expected_trials")
            if case.get("trial_aggregation") not in {"mean", "median", "worst", "pass_rate"}:
                raise ValueError("invalid cases.trial_aggregation")
            contributions = _require_object_list(
                case.get("capability_contributions"), "cases.capability_contributions"
            )
            if not contributions:
                raise ValueError("case capability_contributions must not be empty")
            _validate_unique_objects(contributions, "capability_id", "case capability_contributions")
            for contribution in contributions:
                subcapability_id = _require_text(contribution.get("capability_id"), "capability_contributions.capability_id")
                if subcapability_id not in declared_subcapabilities:
                    raise ValueError(f"undeclared subcapability contribution: {subcapability_id}")
                if _require_unit_interval(contribution.get("weight"), "capability_contributions.weight") <= 0:
                    raise ValueError("capability contribution weight must be greater than zero")
        policy = _require_object(self.evaluation_policy, "evaluation_policy")
        if policy.get("timing") != "after_suite":
            raise ValueError("evaluation_policy.timing must be after_suite")
        if policy.get("judge_mode") != "external_agent":
            raise ValueError("evaluation_policy.judge_mode must be external_agent")
        for key in (
            "criterion_to_subcapability",
            "trial_to_case",
            "case_to_subcapability",
            "subcapability_to_capability",
            "capability_to_overall",
            "hard_failure_policy",
        ):
            _require_text(policy.get(key), f"evaluation_policy.{key}")
        coverage = _require_object(self.coverage_policy, "coverage_policy")
        _require_boolean(coverage.get("require_all_required_cases"), "coverage_policy.require_all_required_cases")
        _require_boolean(coverage.get("require_all_required_capabilities"), "coverage_policy.require_all_required_capabilities")
        _require_unit_interval(coverage.get("minimum_case_coverage"), "coverage_policy.minimum_case_coverage")
        reporting = _require_object(self.reporting, "reporting")
        _require_boolean(reporting.get("report_case_success_rate"), "reporting.report_case_success_rate")
        _require_boolean(reporting.get("report_capability_scores"), "reporting.report_capability_scores")
        _require_boolean(reporting.get("report_resource_usage"), "reporting.report_resource_usage")
        _require_boolean(reporting.get("report_hard_failures"), "reporting.report_hard_failures")

    def to_dict(self) -> dict[str, Any]:
        """Return the complete versioned Suite definition."""
        return deepcopy({
            "schema_version": self.schema_version,
            "suite_id": self.suite_id,
            "version": self.version,
            "name": self.name,
            "description": self.description,
            "case_selection_policy": self.case_selection_policy,
            "capabilities": self.capabilities,
            "cases": self.cases,
            "evaluation_policy": self.evaluation_policy,
            "coverage_policy": self.coverage_policy,
            "reporting": self.reporting,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SuiteSpec":
        """Build a validated SuiteSpec from decoded JSON data."""
        _require_object(data, "SuiteSpec")
        return cls(
            schema_version=data["schema_version"],
            suite_id=data["suite_id"],
            version=data["version"],
            name=data["name"],
            description=data["description"],
            case_selection_policy=data["case_selection_policy"],
            capabilities=deepcopy(data["capabilities"]),
            cases=deepcopy(data["cases"]),
            evaluation_policy=deepcopy(data["evaluation_policy"]),
            coverage_policy=deepcopy(data["coverage_policy"]),
            reporting=deepcopy(data["reporting"]),
        )


@dataclass
class CaseRun:
    """Factual record of one Agent executing one CaseSpec Trial."""

    run_id: str
    suite_run_id: str
    case_id: str
    case_spec_hash: str
    trial_index: int
    wpbench_version: str
    execution: dict[str, Any]
    usage: dict[str, Any]
    interventions: list[dict[str, Any]]
    evidence: dict[str, Any]
    errors: list[dict[str, Any]]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate one Trial record without duplicating Suite-owned identity."""
        _validate_schema_version(self.schema_version, "CaseRun")
        _require_text(self.run_id, "run_id")
        _require_text(self.suite_run_id, "suite_run_id")
        _validate_case_id(_require_text(self.case_id, "case_id"))
        _require_hash(self.case_spec_hash, "case_spec_hash")
        _require_positive_integer(self.trial_index, "trial_index")
        _require_text(self.wpbench_version, "wpbench_version")
        execution = _require_object(self.execution, "execution")
        if execution.get("status") not in VALID_CASE_RUN_STATUSES:
            raise ValueError(f"invalid execution.status: {execution.get('status')}")
        _require_text(execution.get("started_at"), "execution.started_at")
        if execution.get("finished_at") is not None:
            _require_text(execution.get("finished_at"), "execution.finished_at")
        if execution.get("duration_seconds") is not None:
            _require_non_negative_number(execution.get("duration_seconds"), "execution.duration_seconds")
        _require_text(execution.get("stop_reason"), "execution.stop_reason")
        usage = _require_object(self.usage, "usage")
        for key in (
            "llm_calls",
            "tool_calls",
            "input_tokens",
            "output_tokens",
            "total_tokens",
        ):
            value = usage.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"usage.{key} must be a non-negative integer")
        if usage.get("estimated_cost") is not None:
            _require_non_negative_number(usage.get("estimated_cost"), "usage.estimated_cost")
        _require_non_negative_number(usage.get("local_compute_seconds"), "usage.local_compute_seconds")
        _require_non_negative_number(usage.get("remote_compute_seconds"), "usage.remote_compute_seconds")
        _require_object_list(self.interventions, "interventions")
        evidence = _require_object(self.evidence, "evidence")
        _require_text(evidence.get("manifest_path"), "evidence.manifest_path")
        _require_hash(evidence.get("manifest_hash"), "evidence.manifest_hash")
        _require_object_list(evidence.get("items"), "evidence.items")
        _require_object_list(self.errors, "errors")

    def to_dict(self) -> dict[str, Any]:
        """Return the complete factual CaseRun record."""
        return deepcopy({
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "suite_run_id": self.suite_run_id,
            "case_id": self.case_id,
            "case_spec_hash": self.case_spec_hash,
            "trial_index": self.trial_index,
            "wpbench_version": self.wpbench_version,
            "execution": self.execution,
            "usage": self.usage,
            "interventions": self.interventions,
            "evidence": self.evidence,
            "errors": self.errors,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CaseRun":
        """Build a validated CaseRun from decoded JSON data."""
        _require_object(data, "CaseRun")
        return cls(
            schema_version=data["schema_version"],
            run_id=data["run_id"],
            suite_run_id=data["suite_run_id"],
            case_id=data["case_id"],
            case_spec_hash=data["case_spec_hash"],
            trial_index=data["trial_index"],
            wpbench_version=data["wpbench_version"],
            execution=deepcopy(data["execution"]),
            usage=deepcopy(data["usage"]),
            interventions=deepcopy(data["interventions"]),
            evidence=deepcopy(data["evidence"]),
            errors=deepcopy(data["errors"]),
        )


@dataclass
class SuiteRun:
    """Authoritative identity, environment, execution, and freeze record for a Suite."""

    suite_run_id: str
    suite_id: str
    suite_version: str
    suite_spec_path: str
    suite_spec_hash: str
    wpbench_version: str
    anonymous_subject_id: str
    subject: dict[str, Any]
    environment: dict[str, Any]
    execution_policy: dict[str, Any]
    execution: dict[str, Any]
    case_runs: list[dict[str, Any]]
    resource_usage: dict[str, Any]
    interventions: list[dict[str, Any]]
    suite_errors: list[dict[str, Any]]
    evidence_freeze: dict[str, Any]
    evaluation: dict[str, Any]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate Suite-wide identity and links to every CaseRun Trial."""
        _validate_schema_version(self.schema_version, "SuiteRun")
        _require_text(self.suite_run_id, "suite_run_id")
        _require_text(self.suite_id, "suite_id")
        _require_text(self.suite_version, "suite_version")
        _require_text(self.suite_spec_path, "suite_spec_path")
        _require_hash(self.suite_spec_hash, "suite_spec_hash")
        _require_text(self.wpbench_version, "wpbench_version")
        _require_text(self.anonymous_subject_id, "anonymous_subject_id")
        subject = _require_object(self.subject, "subject")
        _require_text(subject.get("agent_name"), "subject.agent_name")
        _require_text(subject.get("agent_version"), "subject.agent_version")
        _require_text(subject.get("adapter_name"), "subject.adapter_name")
        _require_text(subject.get("config_snapshot_path"), "subject.config_snapshot_path")
        _require_hash(subject.get("config_snapshot_hash"), "subject.config_snapshot_hash")
        _require_object_list(subject.get("models"), "subject.models")
        environment = _require_object(self.environment, "environment")
        _require_text(environment.get("environment_id"), "environment.environment_id")
        _require_text(environment.get("snapshot_path"), "environment.snapshot_path")
        _require_hash(environment.get("snapshot_hash"), "environment.snapshot_hash")
        _require_text(environment.get("code_version"), "environment.code_version")
        _require_text(environment.get("code_commit"), "environment.code_commit")
        _require_boolean(environment.get("working_tree_dirty"), "environment.working_tree_dirty")
        policy = _require_object(self.execution_policy, "execution_policy")
        if policy.get("case_order") not in {"declared", "randomized"}:
            raise ValueError("invalid execution_policy.case_order")
        _require_positive_integer(policy.get("parallelism"), "execution_policy.parallelism")
        _require_boolean(policy.get("automatic_retry"), "execution_policy.automatic_retry")
        _require_boolean(policy.get("unplanned_retry_allowed"), "execution_policy.unplanned_retry_allowed")
        for key in ("global_time_budget_seconds", "global_token_budget"):
            value = policy.get(key)
            if value is not None:
                _require_positive_integer(value, f"execution_policy.{key}")
        execution = _require_object(self.execution, "execution")
        if execution.get("status") not in VALID_SUITE_RUN_STATUSES:
            raise ValueError(f"invalid SuiteRun execution.status: {execution.get('status')}")
        _require_text(execution.get("started_at"), "execution.started_at")
        if execution.get("finished_at") is not None:
            _require_text(execution.get("finished_at"), "execution.finished_at")
        if execution.get("duration_seconds") is not None:
            _require_non_negative_number(execution.get("duration_seconds"), "execution.duration_seconds")
        _require_object_list(self.case_runs, "case_runs")
        seen_trials: set[tuple[str, int]] = set()
        for case_run in self.case_runs:
            case_id = _require_text(case_run.get("case_id"), "case_runs.case_id")
            _validate_case_id(case_id)
            trial_index = _require_positive_integer(case_run.get("trial_index"), "case_runs.trial_index")
            key = (case_id, trial_index)
            if key in seen_trials:
                raise ValueError(f"duplicate CaseRun trial: {case_id} trial {trial_index}")
            seen_trials.add(key)
            _require_text(case_run.get("run_id"), "case_runs.run_id")
            if case_run.get("status") not in VALID_CASE_RUN_STATUSES:
                raise ValueError("invalid case_runs.status")
            _require_text(case_run.get("stop_reason"), "case_runs.stop_reason")
            _require_text(case_run.get("run_path"), "case_runs.run_path")
            _require_hash(case_run.get("run_hash"), "case_runs.run_hash")
            _require_text(case_run.get("evidence_manifest_path"), "case_runs.evidence_manifest_path")
            _require_hash(case_run.get("evidence_manifest_hash"), "case_runs.evidence_manifest_hash")
        usage = _require_object(self.resource_usage, "resource_usage")
        for key in ("llm_calls", "tool_calls", "input_tokens", "output_tokens", "total_tokens"):
            value = usage.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"resource_usage.{key} must be a non-negative integer")
        if usage.get("estimated_cost") is not None:
            _require_non_negative_number(usage.get("estimated_cost"), "resource_usage.estimated_cost")
        _require_non_negative_number(usage.get("local_compute_seconds"), "resource_usage.local_compute_seconds")
        _require_non_negative_number(usage.get("remote_compute_seconds"), "resource_usage.remote_compute_seconds")
        _require_object_list(self.interventions, "interventions")
        _require_object_list(self.suite_errors, "suite_errors")
        freeze = _require_object(self.evidence_freeze, "evidence_freeze")
        if freeze.get("status") not in {"mutable", "frozen"}:
            raise ValueError("invalid evidence_freeze.status")
        if freeze.get("frozen_at") is not None:
            _require_text(freeze.get("frozen_at"), "evidence_freeze.frozen_at")
        if freeze.get("manifest_path") is not None:
            _require_text(freeze.get("manifest_path"), "evidence_freeze.manifest_path")
        if freeze.get("manifest_hash") is not None:
            _require_hash(freeze.get("manifest_hash"), "evidence_freeze.manifest_hash")
        evaluation = _require_object(self.evaluation, "evaluation")
        if evaluation.get("status") not in {"pending", "bundle_ready", "submitted", "evaluated", "invalid"}:
            raise ValueError("invalid evaluation.status")
        for key in ("bundle_path", "bundle_hash", "final_result_path"):
            value = evaluation.get(key)
            if value is not None:
                (_require_hash if key.endswith("hash") else _require_text)(value, f"evaluation.{key}")
        _require_text_list(evaluation.get("judge_submission_paths"), "evaluation.judge_submission_paths")

    def to_dict(self) -> dict[str, Any]:
        """Return the authoritative Suite execution record."""
        return deepcopy({
            "schema_version": self.schema_version,
            "suite_run_id": self.suite_run_id,
            "suite_id": self.suite_id,
            "suite_version": self.suite_version,
            "suite_spec_path": self.suite_spec_path,
            "suite_spec_hash": self.suite_spec_hash,
            "wpbench_version": self.wpbench_version,
            "anonymous_subject_id": self.anonymous_subject_id,
            "subject": self.subject,
            "environment": self.environment,
            "execution_policy": self.execution_policy,
            "execution": self.execution,
            "case_runs": self.case_runs,
            "resource_usage": self.resource_usage,
            "interventions": self.interventions,
            "suite_errors": self.suite_errors,
            "evidence_freeze": self.evidence_freeze,
            "evaluation": self.evaluation,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SuiteRun":
        """Build a validated SuiteRun from decoded JSON data."""
        _require_object(data, "SuiteRun")
        return cls(
            schema_version=data["schema_version"],
            suite_run_id=data["suite_run_id"],
            suite_id=data["suite_id"],
            suite_version=data["suite_version"],
            suite_spec_path=data["suite_spec_path"],
            suite_spec_hash=data["suite_spec_hash"],
            wpbench_version=data["wpbench_version"],
            anonymous_subject_id=data["anonymous_subject_id"],
            subject=deepcopy(data["subject"]),
            environment=deepcopy(data["environment"]),
            execution_policy=deepcopy(data["execution_policy"]),
            execution=deepcopy(data["execution"]),
            case_runs=deepcopy(data["case_runs"]),
            resource_usage=deepcopy(data["resource_usage"]),
            interventions=deepcopy(data["interventions"]),
            suite_errors=deepcopy(data["suite_errors"]),
            evidence_freeze=deepcopy(data["evidence_freeze"]),
            evaluation=deepcopy(data["evaluation"]),
        )


@dataclass
class JudgeSubmission:
    """Raw Criterion judgments returned by an external scoring Agent."""

    submission_id: str
    suite_run_id: str
    wpbench_version: str
    prompt_template_id: str
    submission_status: str
    evaluator: dict[str, Any]
    source: dict[str, Any]
    case_results: list[dict[str, Any]]
    global_uncertainties: list[dict[str, Any]]
    submission_errors: list[dict[str, Any]]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate external judgments without calculating any weighted score."""
        _validate_schema_version(self.schema_version, "JudgeSubmission")
        _require_text(self.submission_id, "submission_id")
        _require_text(self.suite_run_id, "suite_run_id")
        _require_text(self.wpbench_version, "wpbench_version")
        _require_text(self.prompt_template_id, "prompt_template_id")
        if self.submission_status not in VALID_JUDGE_STATUSES:
            raise ValueError("invalid submission_status")
        evaluator = _require_object(self.evaluator, "evaluator")
        for key in ("platform", "model", "model_version", "evaluated_at"):
            _require_text(evaluator.get(key), f"evaluator.{key}")
        source = _require_object(self.source, "source")
        _require_text(source.get("batch_manifest_path"), "source.batch_manifest_path")
        _require_hash(source.get("batch_manifest_hash"), "source.batch_manifest_hash")
        if source.get("hash_verification") not in {"verified", "not_verified", "mismatch"}:
            raise ValueError("invalid source.hash_verification")
        _require_object_list(self.case_results, "case_results")
        seen_trials: set[tuple[str, int]] = set()
        for case_result in self.case_results:
            case_id = _require_text(case_result.get("case_id"), "case_results.case_id")
            _validate_case_id(case_id)
            trial_index = _require_positive_integer(case_result.get("trial_index"), "case_results.trial_index")
            key = (case_id, trial_index)
            if key in seen_trials:
                raise ValueError(f"duplicate judged Trial: {case_id} trial {trial_index}")
            seen_trials.add(key)
            _require_text(case_result.get("run_id"), "case_results.run_id")
            if case_result.get("status") not in {"evaluated", "partially_evaluated", "not_evaluable"}:
                raise ValueError("invalid case_results.status")
            review = _require_object(case_result.get("evidence_review"), "case_results.evidence_review")
            if review.get("status") not in {"complete", "partial", "unavailable", "conflicting"}:
                raise ValueError("invalid evidence_review.status")
            for review_key in ("missing", "unreadable", "conflicts"):
                _require_text_list(review.get(review_key), f"evidence_review.{review_key}")
            capability_results = _require_object_list(case_result.get("capability_results"), "case_results.capability_results")
            _validate_unique_objects(capability_results, "capability_id", "case_results.capability_results")
            for capability_result in capability_results:
                capability_id = _require_text(capability_result.get("capability_id"), "capability_results.capability_id")
                _validate_capability_id(capability_id, allow_parent=False)
                criterion_results = _require_object_list(capability_result.get("criterion_results"), "capability_results.criterion_results")
                _validate_unique_objects(criterion_results, "criterion_id", "criterion_results")
                for criterion in criterion_results:
                    if criterion.get("status") not in {"evaluated", "not_evaluable"}:
                        raise ValueError("invalid criterion status")
                    score = criterion.get("score")
                    if score is not None:
                        _require_unit_interval(score, "criterion.score")
                    if criterion.get("status") == "evaluated" and score is None:
                        raise ValueError("evaluated criterion must have a score")
                    if criterion.get("status") == "not_evaluable" and score is not None:
                        raise ValueError("not_evaluable criterion score must be null")
                    _require_text(criterion.get("reason"), "criterion.reason")
                    _require_text_list(criterion.get("evidence_refs"), "criterion.evidence_refs")
                    if criterion.get("confidence") not in {"high", "medium", "low"}:
                        raise ValueError("invalid criterion.confidence")
                checks = _require_object_list(capability_result.get("hard_failure_checks"), "capability_results.hard_failure_checks")
                _validate_unique_objects(checks, "rule_id", "hard_failure_checks")
                for check in checks:
                    if check.get("status") not in {"triggered", "not_triggered", "uncertain"}:
                        raise ValueError("invalid hard failure check status")
                    _require_text(check.get("reason"), "hard_failure_checks.reason")
                    _require_text_list(check.get("evidence_refs"), "hard_failure_checks.evidence_refs")
                _require_object_list(capability_result.get("uncertainties"), "capability_results.uncertainties")
            _require_text(case_result.get("summary"), "case_results.summary")
        _require_object_list(self.global_uncertainties, "global_uncertainties")
        _require_object_list(self.submission_errors, "submission_errors")

    def to_dict(self) -> dict[str, Any]:
        """Return raw external judgments with no benchmark aggregation."""
        return deepcopy({
            "schema_version": self.schema_version,
            "submission_id": self.submission_id,
            "suite_run_id": self.suite_run_id,
            "wpbench_version": self.wpbench_version,
            "prompt_template_id": self.prompt_template_id,
            "submission_status": self.submission_status,
            "evaluator": self.evaluator,
            "source": self.source,
            "case_results": self.case_results,
            "global_uncertainties": self.global_uncertainties,
            "submission_errors": self.submission_errors,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JudgeSubmission":
        """Build a validated JudgeSubmission from decoded JSON data."""
        _require_object(data, "JudgeSubmission")
        return cls(
            schema_version=data["schema_version"],
            submission_id=data["submission_id"],
            suite_run_id=data["suite_run_id"],
            wpbench_version=data["wpbench_version"],
            prompt_template_id=data["prompt_template_id"],
            submission_status=data["submission_status"],
            evaluator=deepcopy(data["evaluator"]),
            source=deepcopy(data["source"]),
            case_results=deepcopy(data["case_results"]),
            global_uncertainties=deepcopy(data["global_uncertainties"]),
            submission_errors=deepcopy(data["submission_errors"]),
        )


@dataclass
class SuiteEvaluationResult:
    """Official weighted result calculated from validated JudgeSubmission data."""

    suite_evaluation_id: str
    suite_run_id: str
    suite_id: str
    suite_version: str
    status: str
    subject: dict[str, Any]
    judge_submissions: list[dict[str, Any]]
    coverage: dict[str, Any]
    case_results: list[dict[str, Any]]
    capability_results: list[dict[str, Any]]
    overall_result: dict[str, Any]
    resource_usage: dict[str, Any]
    uncertainties: list[dict[str, Any]]
    validation_errors: list[dict[str, Any]]
    evaluated_at: str
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        """Validate official scores, coverage, and links to raw submissions."""
        _validate_schema_version(self.schema_version, "SuiteEvaluationResult")
        _require_text(self.suite_evaluation_id, "suite_evaluation_id")
        _require_text(self.suite_run_id, "suite_run_id")
        _require_text(self.suite_id, "suite_id")
        _require_text(self.suite_version, "suite_version")
        if self.status not in VALID_SUITE_EVALUATION_STATUSES:
            raise ValueError("invalid SuiteEvaluationResult.status")
        subject = _require_object(self.subject, "subject")
        _require_text(subject.get("agent_name"), "subject.agent_name")
        _require_text(subject.get("agent_version"), "subject.agent_version")
        _require_object_list(subject.get("models"), "subject.models")
        _require_object_list(self.judge_submissions, "judge_submissions")
        _validate_unique_objects(self.judge_submissions, "submission_id", "judge_submissions")
        for submission in self.judge_submissions:
            _require_text(submission.get("path"), "judge_submissions.path")
            _require_hash(submission.get("hash"), "judge_submissions.hash")
        coverage = _require_object(self.coverage, "coverage")
        for key in ("planned_cases", "evaluated_trials", "not_evaluable_trials"):
            value = coverage.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"coverage.{key} must be a non-negative integer")
        _require_unit_interval(coverage.get("case_coverage"), "coverage.case_coverage")
        _require_unit_interval(coverage.get("capability_coverage"), "coverage.capability_coverage")
        _require_object_list(self.case_results, "case_results")
        seen_trials: set[tuple[str, int]] = set()
        for case_result in self.case_results:
            case_id = _require_text(case_result.get("case_id"), "case_results.case_id")
            _validate_case_id(case_id)
            trial_index = _require_positive_integer(case_result.get("trial_index"), "case_results.trial_index")
            key = (case_id, trial_index)
            if key in seen_trials:
                raise ValueError(f"duplicate evaluated Trial: {case_id} trial {trial_index}")
            seen_trials.add(key)
            _require_text(case_result.get("run_id"), "case_results.run_id")
            if case_result.get("task_status") not in {"success", "failed", "not_evaluable"}:
                raise ValueError("invalid case_results.task_status")
            capability_results = _require_object_list(case_result.get("capability_results"), "case_results.capability_results")
            for capability_result in capability_results:
                capability_id = _require_text(capability_result.get("capability_id"), "case capability_results.capability_id")
                _validate_capability_id(capability_id, allow_parent=False)
                score = capability_result.get("score")
                if score is not None:
                    _require_unit_interval(score, "case capability_results.score")
                _require_unit_interval(capability_result.get("pass_threshold"), "case capability_results.pass_threshold")
                if not isinstance(capability_result.get("passed"), bool) and capability_result.get("passed") is not None:
                    raise ValueError("case capability_results.passed must be boolean or null")
                _require_object_list(capability_result.get("criterion_results"), "case capability_results.criterion_results")
                _require_object_list(capability_result.get("hard_failures"), "case capability_results.hard_failures")
            _require_object_list(case_result.get("uncertainties"), "case_results.uncertainties")
        _require_object_list(self.capability_results, "capability_results")
        _validate_unique_objects(self.capability_results, "capability_id", "capability_results")
        for capability_result in self.capability_results:
            capability_id = _require_text(capability_result.get("capability_id"), "capability_results.capability_id")
            _validate_capability_id(capability_id, allow_parent=True)
            _require_text(capability_result.get("name"), "capability_results.name")
            _require_unit_interval(capability_result.get("weight"), "capability_results.weight")
            score = capability_result.get("score")
            if score is not None:
                _require_unit_interval(score, "capability_results.score")
            _require_unit_interval(capability_result.get("coverage"), "capability_results.coverage")
            subcapabilities = _require_object_list(capability_result.get("subcapabilities"), "capability_results.subcapabilities")
            for subcapability in subcapabilities:
                subcapability_id = _require_text(subcapability.get("capability_id"), "subcapabilities.capability_id")
                _validate_capability_id(subcapability_id, allow_parent=False)
                sub_score = subcapability.get("score")
                if sub_score is not None:
                    _require_unit_interval(sub_score, "subcapabilities.score")
                _require_unit_interval(subcapability.get("coverage"), "subcapabilities.coverage")
        overall = _require_object(self.overall_result, "overall_result")
        for key in ("score", "score_100"):
            value = overall.get(key)
            if value is not None:
                if key == "score":
                    _require_unit_interval(value, "overall_result.score")
                elif not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 100:
                    raise ValueError("overall_result.score_100 must be between 0 and 100")
        _require_unit_interval(overall.get("task_success_rate"), "overall_result.task_success_rate")
        hard_failure_count = overall.get("hard_failure_count")
        if not isinstance(hard_failure_count, int) or isinstance(hard_failure_count, bool) or hard_failure_count < 0:
            raise ValueError("overall_result.hard_failure_count must be a non-negative integer")
        _require_boolean(overall.get("evaluation_complete"), "overall_result.evaluation_complete")
        _require_object(self.resource_usage, "resource_usage")
        _require_object_list(self.uncertainties, "uncertainties")
        _require_object_list(self.validation_errors, "validation_errors")
        _require_text(self.evaluated_at, "evaluated_at")

    def to_dict(self) -> dict[str, Any]:
        """Return the official Suite result and its nested Case results."""
        return deepcopy({
            "schema_version": self.schema_version,
            "suite_evaluation_id": self.suite_evaluation_id,
            "suite_run_id": self.suite_run_id,
            "suite_id": self.suite_id,
            "suite_version": self.suite_version,
            "status": self.status,
            "subject": self.subject,
            "judge_submissions": self.judge_submissions,
            "coverage": self.coverage,
            "case_results": self.case_results,
            "capability_results": self.capability_results,
            "overall_result": self.overall_result,
            "resource_usage": self.resource_usage,
            "uncertainties": self.uncertainties,
            "validation_errors": self.validation_errors,
            "evaluated_at": self.evaluated_at,
        })

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SuiteEvaluationResult":
        """Build a validated SuiteEvaluationResult from decoded JSON data."""
        _require_object(data, "SuiteEvaluationResult")
        return cls(
            schema_version=data["schema_version"],
            suite_evaluation_id=data["suite_evaluation_id"],
            suite_run_id=data["suite_run_id"],
            suite_id=data["suite_id"],
            suite_version=data["suite_version"],
            status=data["status"],
            subject=deepcopy(data["subject"]),
            judge_submissions=deepcopy(data["judge_submissions"]),
            coverage=deepcopy(data["coverage"]),
            case_results=deepcopy(data["case_results"]),
            capability_results=deepcopy(data["capability_results"]),
            overall_result=deepcopy(data["overall_result"]),
            resource_usage=deepcopy(data["resource_usage"]),
            uncertainties=deepcopy(data["uncertainties"]),
            validation_errors=deepcopy(data["validation_errors"]),
            evaluated_at=data["evaluated_at"],
        )
