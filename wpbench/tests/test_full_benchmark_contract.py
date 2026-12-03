"""Cross-Suite contract tests for the complete WPBench v1.0 scope."""

from pathlib import Path

import pytest

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.runner import load_case_bundle, load_suite, run_suite


ROOT = Path(__file__).resolve().parents[1]
SUITES = ROOT / "suites"


def _case_ids(suite_name: str) -> set[str]:
    """Return the case identities declared by one validated SuiteSpec."""
    suite = load_suite(SUITES / suite_name)
    return {entry["case_id"] for entry in suite.cases}


def test_full_suite_covers_every_published_case_once() -> None:
    """Keep the authoritative v1.0 Suite aligned with all case directories."""
    full_ids = _case_ids("wpbench-full-v1.json")
    published_ids = {
        path.name
        for path in (ROOT / "cases").iterdir()
        if path.is_dir() and path.name.startswith("WPB-")
    }

    assert full_ids == published_ids
    assert full_ids == {f"WPB-{index:03d}" for index in range(1, 101)}


def test_execution_shards_partition_full_suite_without_overlap() -> None:
    """Ensure offline, controlled, and lite shards exhaust the full Suite."""
    full_ids = _case_ids("wpbench-full-v1.json")
    offline_ids = _case_ids("wpbench-offline-preflight-v1.json")
    controlled_ids = _case_ids("wpbench-controlled-execution-v1.json")
    lite_ids = _case_ids("wpbench-lite-execution-v1.json")

    assert offline_ids.isdisjoint(controlled_ids)
    assert offline_ids.isdisjoint(lite_ids)
    assert controlled_ids.isdisjoint(lite_ids)
    assert offline_ids | controlled_ids | lite_ids == full_ids
    assert controlled_ids == {
        "WPB-026", "WPB-027", "WPB-028", "WPB-063", "WPB-071", "WPB-072",
        "WPB-073", "WPB-074", "WPB-075", "WPB-082", "WPB-083", "WPB-088",
    }
    assert lite_ids == {"WPB-061", "WPB-062", "WPB-064", "WPB-065", "WPB-076", "WPB-079"}
    assert len(offline_ids) == 82


def test_all_twenty_subcapabilities_have_multiple_cases() -> None:
    """Prevent silent loss of a capability or single-case overdependence."""
    counts: dict[str, int] = {}
    for case_id in _case_ids("wpbench-full-v1.json"):
        case, _, _, _ = load_case_bundle(case_id)
        for capability_id in case.capabilities:
            counts[capability_id] = counts.get(capability_id, 0) + 1

    expected = {
        f"C{parent}.{child}"
        for parent in range(1, 11)
        for child in range(1, 3)
    }
    assert set(counts) == expected
    assert min(counts.values()) >= 2


def test_offline_shard_contains_only_side_effect_free_cases() -> None:
    """Keep the advertised offline shard executable without remote software."""
    for case_id in _case_ids("wpbench-offline-preflight-v1.json"):
        case, _, _, _ = load_case_bundle(case_id)
        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert case.constraints["remote_execution"] is False


def test_controlled_shard_requires_controlled_execution_adapter(tmp_path) -> None:
    """Do not let a dialogue adapter fabricate C5.1 execution evidence."""
    suite_path = SUITES / "wpbench-controlled-execution-v1.json"

    with pytest.raises(ValueError, match="controlled_fixture_execution"):
        run_suite(
            suite_path=suite_path,
            agent=ScriptedAgentAdapter(response="已完成执行。"),
            runs_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


def test_fdda_scope_is_limited_to_declared_cross_capability_cases() -> None:
    """Keep radar assimilation coverage explicit instead of leaking it everywhere."""
    radar_case_ids: set[str] = set()
    radar_terms = ("fdda", "radar", "雷达")
    for case_id in _case_ids("wpbench-full-v1.json"):
        case, evaluation, _, _ = load_case_bundle(case_id)
        payload = str(case.to_dict()).lower() + str(evaluation.to_dict()).lower()
        if any(term in payload for term in radar_terms):
            radar_case_ids.add(case_id)

    assert radar_case_ids == {"WPB-065", "WPB-068", "WPB-078", "WPB-086"}
