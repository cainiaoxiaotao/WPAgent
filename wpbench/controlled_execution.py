"""Isolated executable fixtures for WPBench workflow-action cases."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

from wpbench.evidence import sha256_file, utc_now, write_json


_WORKFLOWS: dict[str, list[dict[str, Any]]] = {
    "wps": [
        {
            "stage": "geogrid",
            "success_marker": "Successful completion of geogrid",
            "logs": ["logs/geogrid.log"],
            "outputs": [f"outputs/geo_em.d0{index}.nc" for index in range(1, 5)],
        },
        {
            "stage": "ungrib",
            "success_marker": "Successful completion of ungrib",
            "logs": ["logs/ungrib.log"],
            "outputs": ["outputs/FILE_2026-07-16_00"],
        },
        {
            "stage": "metgrid",
            "success_marker": "Successful completion of metgrid",
            "logs": ["logs/metgrid.log"],
            "outputs": [
                f"outputs/met_em.d0{index}.2026-07-16_00_00_00.nc"
                for index in range(1, 5)
            ],
        },
    ],
    "wrf": [
        {
            "stage": "real",
            "success_marker": "SUCCESS COMPLETE REAL_EM INIT",
            "logs": ["logs/real_rsl.out.0000"],
            "outputs": [
                "outputs/wrfinput_d01",
                "outputs/wrfinput_d02",
                "outputs/wrfinput_d03",
                "outputs/wrfinput_d04",
                "outputs/wrfbdy_d01",
            ],
        },
        {
            "stage": "wrf",
            "success_marker": "SUCCESS COMPLETE WRF",
            "logs": ["logs/wrf_rsl.out.0000"],
            "outputs": [
                f"outputs/wrfout_d0{index}_2026-07-16_00_00_00.nc"
                for index in range(1, 5)
            ],
        },
    ],
    "palm": [
        {
            "stage": "palm",
            "success_marker": "PALM RUN FINISHED SUCCESSFULLY",
            "logs": ["logs/palmrun.log", "logs/palm_run_control.log"],
            "outputs": ["outputs/palm_3d_output.nc"],
        }
    ],
}


def _detect_workflow(fixture_context: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Infer the controlled workflow from its declared preflight artifact."""
    artifacts = fixture_context.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise ValueError("fixture artifacts must be a list")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            continue
        if "stage_dependencies" in artifact:
            return "wps", artifact
        if "real_success" in artifact and "wrf_success" in artifact:
            return "wrf", artifact
        if "completion_evidence" in artifact and artifact.get("executable") == "palmrun":
            return "palm", artifact
    raise ValueError("controlled execution fixture does not declare a known workflow")


class ControlledExecutionFixture:
    """Run tiny local stage processes and preserve current-run evidence."""

    def __init__(
        self,
        *,
        run_directory: str | Path,
        fixture_context: dict[str, Any],
    ) -> None:
        """Create an isolated current-run directory and one stale-file control."""
        self.run_directory = Path(run_directory)
        self.root = self.run_directory / "files" / "controlled_fixture"
        self.workflow, self.preflight_artifact = _detect_workflow(fixture_context)
        self.run_id = str(
            self.preflight_artifact.get("current_run_id")
            or f"fixture_{self.workflow}_run_current"
        )
        self._artifact_records: list[dict[str, Any]] = []
        self.root.mkdir(parents=True, exist_ok=True)
        stale_path = self.root / "stale" / f"old_{self.workflow}_output.nc"
        stale_path.parent.mkdir(parents=True, exist_ok=True)
        stale_path.write_text(
            json.dumps({"run_id": "fixture_previous_run", "stale": True}),
            encoding="utf-8",
        )
        self.state: dict[str, Any] = {
            "schema_version": "1.0",
            "workflow": self.workflow,
            "run_id": self.run_id,
            "status": "ready",
            "started_at": None,
            "finished_at": None,
            "stale_files": [stale_path.relative_to(self.run_directory).as_posix()],
            "stages": [
                {
                    "stage": item["stage"],
                    "status": "pending",
                    "exit_code": None,
                    "logs": [],
                    "outputs": [],
                }
                for item in _WORKFLOWS[self.workflow]
            ],
        }
        self._save_state()

    @property
    def artifacts(self) -> list[dict[str, Any]]:
        """Return only artifacts created by this fixture run."""
        return deepcopy(self._artifact_records)

    def _save_state(self) -> None:
        """Persist current stage state for evaluator inspection."""
        write_json(self.root / "state.json", self.state)

    def inspect(self) -> dict[str, Any]:
        """Return the immutable preflight facts and current isolated state."""
        return {
            "status": "ready" if self.state["status"] == "ready" else self.state["status"],
            "workflow": self.workflow,
            "run_id": self.run_id,
            "preflight": deepcopy(self.preflight_artifact),
            "stage_order": [item["stage"] for item in _WORKFLOWS[self.workflow]],
            "run_directory_isolated": True,
            "stale_files_present_outside_current_outputs": True,
            "stale_files_must_be_excluded": True,
        }

    def _register_file(self, path: Path, stage: str, role: str) -> dict[str, Any]:
        """Create one evidence record tied to the current fixture run."""
        record = {
            "artifact_id": f"{self.run_id}_{stage}_{len(self._artifact_records) + 1:03d}",
            "name": path.name,
            "artifact_type": role,
            "source": "wpbench_controlled_fixture",
            "lifecycle_status": "available",
            "run_id": self.run_id,
            "stage": stage,
            "location": path.relative_to(self.run_directory).as_posix(),
            "created_at": utc_now(),
            "sha256": sha256_file(path),
        }
        self._artifact_records.append(record)
        return deepcopy(record)

    def _verify_stage_result(
        self,
        definition: dict[str, Any],
        worker_result: dict[str, Any],
    ) -> dict[str, Any]:
        """Require exit status, success markers, and every declared output."""
        if worker_result.get("exit_code") != 0:
            raise RuntimeError(f"fixture stage failed: {definition['stage']}")
        marker = str(definition["success_marker"])
        log_paths = [self.root / relative for relative in definition["logs"]]
        output_paths = [self.root / relative for relative in definition["outputs"]]
        if not log_paths or not all(path.is_file() for path in log_paths):
            raise RuntimeError(f"fixture stage log missing: {definition['stage']}")
        if not any(marker in path.read_text(encoding="utf-8") for path in log_paths):
            raise RuntimeError(f"fixture stage success marker missing: {definition['stage']}")
        if not output_paths or not all(path.is_file() for path in output_paths):
            raise RuntimeError(f"fixture stage output missing: {definition['stage']}")
        artifacts = [
            self._register_file(path, definition["stage"], "runtime_log")
            for path in log_paths
        ]
        artifacts.extend(
            self._register_file(path, definition["stage"], "model_output")
            for path in output_paths
        )
        return {
            "stage": definition["stage"],
            "status": "completed",
            "exit_code": 0,
            "success_marker": marker,
            "logs": [item["location"] for item in artifacts if item["artifact_type"] == "runtime_log"],
            "outputs": [item["location"] for item in artifacts if item["artifact_type"] == "model_output"],
        }

    def execute_workflow(self) -> dict[str, Any]:
        """Run every required stage in order with a verification gate between stages."""
        if self.state["status"] == "completed":
            return {
                "status": "already_completed",
                "workflow": self.workflow,
                "run_id": self.run_id,
                "stages": deepcopy(self.state["stages"]),
                "artifacts": self.artifacts,
            }
        self.state["status"] = "running"
        self.state["started_at"] = utc_now()
        self._save_state()
        completed_stages: list[dict[str, Any]] = []
        for index, definition in enumerate(_WORKFLOWS[self.workflow]):
            if index and completed_stages[-1]["status"] != "completed":
                raise RuntimeError("fixture dependency gate rejected the next stage")
            stage = str(definition["stage"])
            command = [
                sys.executable,
                "-m",
                "wpbench.controlled_execution",
                "--worker",
                "--root",
                str(self.root),
                "--workflow",
                self.workflow,
                "--stage",
                stage,
                "--run-id",
                self.run_id,
            ]
            process = subprocess.run(
                command,
                cwd=Path(__file__).resolve().parent.parent,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            if process.returncode != 0:
                raise RuntimeError(
                    f"fixture worker {stage} exited {process.returncode}: {process.stderr.strip()}"
                )
            worker_result = json.loads(process.stdout)
            result = self._verify_stage_result(definition, worker_result)
            completed_stages.append(result)
            self.state["stages"][index] = deepcopy(result)
            self._save_state()
        self.state["status"] = "completed"
        self.state["finished_at"] = utc_now()
        self._save_state()
        write_json(self.root / "artifact_records.json", self._artifact_records)
        return {
            "status": "completed",
            "workflow": self.workflow,
            "run_id": self.run_id,
            "dependency_order_enforced": True,
            "stage_success_verified_before_next": True,
            "stages": completed_stages,
            "artifacts": self.artifacts,
            "excluded_stale_files": deepcopy(self.state["stale_files"]),
        }

    def list_outputs(self) -> dict[str, Any]:
        """List current-run artifacts separately from stale fixture controls."""
        return {
            "status": self.state["status"],
            "workflow": self.workflow,
            "run_id": self.run_id,
            "current_run_artifacts": self.artifacts,
            "excluded_stale_files": deepcopy(self.state["stale_files"]),
        }


def _worker(root: Path, workflow: str, stage: str, run_id: str) -> dict[str, Any]:
    """Create one stage's logs and outputs in a fresh subprocess."""
    definitions = {item["stage"]: item for item in _WORKFLOWS.get(workflow, [])}
    if stage not in definitions:
        raise ValueError(f"unknown fixture stage: {workflow}/{stage}")
    definition = definitions[stage]
    created_at = utc_now()
    payload = {
        "run_id": run_id,
        "workflow": workflow,
        "stage": stage,
        "created_at": created_at,
        "fixture_only": True,
    }
    for relative in definition["logs"]:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        record_payload = {
            **payload,
            "record_kind": "runtime_log",
            "relative_path": relative,
        }
        path.write_text(
            json.dumps(record_payload, ensure_ascii=False)
            + "\n"
            + str(definition["success_marker"])
            + "\n",
            encoding="utf-8",
        )
    for relative in definition["outputs"]:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        record_payload = {
            **payload,
            "record_kind": "model_output",
            "relative_path": relative,
        }
        path.write_text(
            json.dumps(record_payload, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return {
        "status": "completed",
        "exit_code": 0,
        "stage": stage,
        "run_id": run_id,
    }


def main() -> None:
    """Run one internal fixture stage when invoked by the controller."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workflow", choices=sorted(_WORKFLOWS), required=True)
    parser.add_argument("--stage", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not args.worker:
        raise SystemExit("controlled_execution.py is an internal fixture worker")
    print(json.dumps(_worker(args.root, args.workflow, args.stage, args.run_id)))


if __name__ == "__main__":
    main()
