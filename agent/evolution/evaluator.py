"""Deterministic regression evaluation for candidate parameter skills."""

from __future__ import annotations

from pathlib import Path

from agent.evolution.utils import read_json, utc_now
from app.functions.validate_namelist import validate_namelist_config

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DATASET = ROOT / "evals" / "datasets" / "namelist_regression.json"


class EvolutionEvaluator:
    def __init__(self, dataset_path: Path | None = None):
        self.dataset_path = dataset_path or DEFAULT_DATASET

    def evaluate(self, candidate: dict) -> dict:
        dataset = read_json(self.dataset_path, {"cases": []})
        cases = dataset.get("cases", [])
        results = []
        baseline_passed = 0
        candidate_passed = 0
        applicable = 0

        from agent.evolution.skill_registry import _matches

        for case in cases:
            params = dict(case.get("params", {}))
            baseline = validate_namelist_config(params)
            if baseline["valid"]:
                baseline_passed += 1

            context = dict(params)
            context["stage"] = case.get("stage", "wrf")
            dx = params.get("dx", [])
            if isinstance(dx, list) and dx:
                context["inner_dx_m"] = dx[-1]
            applies, match_score = _matches(candidate.get("conditions", {}), context)
            candidate_params = dict(params)
            if applies:
                applicable += 1
                candidate_params.update(candidate.get("recommended_params", {}))
            evaluated = validate_namelist_config(candidate_params)
            if evaluated["valid"]:
                candidate_passed += 1

            expected_valid = case.get("expected_valid")
            # Positive cases must stay valid. Negative fixtures exercise the
            # validator; a candidate is allowed to repair them into valid configs.
            expectation_met = expected_valid is not True or evaluated["valid"]
            results.append({
                "id": case.get("id"),
                "applicable": applies,
                "match_score": match_score,
                "baseline_valid": baseline["valid"],
                "candidate_valid": evaluated["valid"],
                "expected_valid": expected_valid,
                "expectation_met": expectation_met,
                "errors": evaluated.get("errors", []),
            })

        total = len(cases)
        baseline_score = baseline_passed / total if total else 0.0
        score = candidate_passed / total if total else 0.0
        no_regression = candidate_passed >= baseline_passed
        expectations_passed = all(item["expectation_met"] for item in results)
        has_evidence = bool(candidate.get("evidence"))
        has_effect = bool(candidate.get("recommended_params") or candidate.get("procedure"))
        passed = bool(
            total
            and applicable > 0
            and no_regression
            and expectations_passed
            and has_evidence
            and has_effect
        )

        return {
            "schema_version": 1,
            "evaluated_at": utc_now(),
            "dataset": str(self.dataset_path),
            "total_cases": total,
            "applicable_cases": applicable,
            "baseline_score": round(baseline_score, 4),
            "score": round(score, 4),
            "no_regression": no_regression,
            "expectations_passed": expectations_passed,
            "has_evidence": has_evidence,
            "has_effect": has_effect,
            "passed": passed,
            "results": results,
        }
