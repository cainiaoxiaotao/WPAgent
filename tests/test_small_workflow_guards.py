"""近期运行中暴露的小型工作流门禁回归测试。"""

from __future__ import annotations

from pathlib import Path

from agent.tools.validation.tools import _nonempty_check_results
from app.functions import provider_data
from app.functions.check_remote_env import _detect_levels, _fixed_software_versions
from agent.tools.wrf.tools import _wrf_archive_timeout
from app.functions.provider_wrf import _wrf_completion_evidence, _wrf_monitor_stalled


class _FakeExecutor:
    """记录测试中的远程命令并返回预设结果。"""

    def __init__(self, output: str = "") -> None:
        self.output = output
        self.commands: list[str] = []
        self.uploaded: list[tuple[str, str]] = []

    def execute(self, command: str, timeout: int = 300):
        self.commands.append(command)
        return 0, self.output, ""

    def upload_file(self, local: str | Path, remote: str) -> bool:
        self.uploaded.append((str(local), remote))
        return True


def test_detect_levels_prefers_3d_files_and_adds_surface_level():
    """二维文件排在前面时也应从三维压力层估算 met_em 层数。"""
    executor = _FakeExecutor("37\n")
    files = [
        "-rw-r--r-- 1 user user 10 Jul 1 00:00 2d_20260522.grib",
        "-rw-r--r-- 1 user user 10 Jul 1 00:00 3d_20260522.grib",
    ]

    detected = _detect_levels(executor, "/data/era5", files)

    assert detected == "38"
    assert "3d_20260522.grib" in executor.commands[0]
    assert "2d_20260522.grib" not in executor.commands[0]


def test_detect_levels_does_not_treat_2d_data_as_metgrid_levels():
    """只有二维文件时应报告未知，不能把单层数据误报为两层。"""
    executor = _FakeExecutor("1\n")

    detected = _detect_levels(
        executor,
        "/data/era5",
        ["-rw-r--r-- 1 user user 10 Jul 1 00:00 2d_20260522.grib"],
    )

    assert detected == "N/A"


def test_software_versions_are_fixed_for_the_supported_environment():
    """环境检查应使用固定版本，不能再从远程目录猜测。"""
    versions = _fixed_software_versions()
    assert versions == {
        "wrf_version": "4.7.1",
        "palm_version": "25.10",
        "version_source": "fixed",
    }


def test_upload_to_remote_only_uploads_requested_files(tmp_path, monkeypatch):
    """指定 file_names 后不能把本地历史日期数据一并上传。"""
    wanted = tmp_path / "3d_20260522.grib"
    unwanted = tmp_path / "3d_20260716.grib"
    wanted.write_bytes(b"wanted")
    unwanted.write_bytes(b"unwanted")
    executor = _FakeExecutor()
    monkeypatch.setattr(
        provider_data,
        "_read_config",
        lambda: {
            "data": {
                "local_path": str(tmp_path),
                "remote_path": "/remote/era5",
            }
        },
    )
    monkeypatch.setattr(provider_data, "_connect", lambda: (executor, object()))

    result = provider_data.upload_to_remote(
        "ERA5",
        file_names=["3d_20260522.grib"],
    )

    assert result["status"] == "ok"
    assert result["uploaded"] == 1
    assert executor.uploaded == [
        (str(wanted), "/remote/era5/3d_20260522.grib")
    ]


def test_empty_validation_results_become_failure():
    """没有任何检查项时不能生成 0/0 通过结果。"""
    results = _nonempty_check_results([], level=1)

    assert len(results) == 1
    assert results[0]["check_name"] == "checks_present"
    assert results[0]["passed"] is False


def test_wrf_completion_requires_marker_and_expected_outputs():
    """部分 wrfout 或单独完成标志都不能代表完整 WRF 结束。"""
    executor = _FakeExecutor("SUCCESS COMPLETE WRF\n")

    incomplete = _wrf_completion_evidence(executor, "/run/wrf", 59, 61)
    complete = _wrf_completion_evidence(executor, "/run/wrf", 61, 61)

    assert incomplete["complete"] is False
    assert "actual=59" in incomplete["reason"]
    assert complete["complete"] is True


def test_wrf_monitor_timeout_is_based_on_inactivity_not_total_runtime():
    """运行超过四小时但刚有新进展时，监控不能误判超时。"""
    now = 20_000.0

    assert _wrf_monitor_stalled(now, now - 120, 14_400) is False
    assert _wrf_monitor_stalled(now, now - 14_400, 14_400) is True


def test_large_wrf_archive_gets_size_aware_timeout():
    """大体积 WRF 结果打包不能继续使用固定 300 秒超时。"""
    eight_gib = 8 * 1024 * 1024 * 1024

    assert _wrf_archive_timeout(0) == 900
    assert 900 < _wrf_archive_timeout(eight_gib) <= 7200
