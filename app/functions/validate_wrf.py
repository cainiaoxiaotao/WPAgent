"""validate_wrf — 远程验证 WRF 输出文件完整性。

检查远程服务器上 wrfout 文件是否存在、非空、以及所有期望域是否都有输出。
"""

from __future__ import annotations

from app.core.errors import ErrorCodes, ServiceError
from app.core.result import ServiceResult


def validate_wrf(wrf_run_dir: str, wrfout_domains: list[int], case_id: str = "") -> ServiceResult:
    """远程验证 WRF 输出。

    Args:
        wrf_run_dir: 远程 WRF run 目录
        wrfout_domains: 期望的域编号列表，如 [1, 2, 3, 4]
        case_id: 案例 ID（可选）

    Returns:
        ServiceResult — data 包含各域文件检查结果
    """
    try:
        exe = _connect()
    except Exception as e:
        return ServiceResult.failed(message=f"SSH 连接失败: {e}")

    results = {}
    all_ok = True
    for d in wrfout_domains:
        pattern = f"{wrf_run_dir}/wrfout_d0{d:1d}*"
        ec, out, _ = exe.execute(f"ls {pattern} 2>/dev/null | head -5")
        files = [f.strip() for f in out.split("\n") if f.strip()] if out else []
        sizes = []
        for f in files:
            _, size_out, _ = exe.execute(f"stat -c%s {f} 2>/dev/null || echo 0")
            size = int(size_out.strip()) if size_out.strip().isdigit() else 0
            sizes.append(size)

        domain_ok = len(files) > 0 and all(s > 0 for s in sizes)
        if not domain_ok:
            all_ok = False

        results[f"d{d:02d}"] = {
            "exists": len(files) > 0,
            "file_count": len(files),
            "files": files,
            "sizes": sizes,
            "total_bytes": sum(sizes),
            "valid": domain_ok,
        }

    if all_ok:
        file_summary = "; ".join(f"d{d}: {results[f'd{d:02d}']['file_count']} files" for d in wrfout_domains)
        return ServiceResult.succeeded(
            message=f"WRF 验证通过: {file_summary}",
            data={"domains": results, "all_valid": True},
        )

    failed = [d for d in wrfout_domains if not results[f"d{d:02d}"]["valid"]]
    return ServiceResult.failed(
        error=ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"WRF 验证失败，域 {failed} 输出缺失或为空"),
        data={"domains": results, "all_valid": False},
    )


def _connect():
    """建立 SSH 连接。"""
    from pathlib import Path
    from app.services.ssh_skill_client import get_shared_client

    cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        import yaml
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except ImportError:
        import json
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    ssh_alias = cfg.get("server", {}).get("ssh_alias", "wrf-server")
    exe = get_shared_client(ssh_alias)
    wrf_home = cfg.get("wrf", {}).get("home", "/home/zuofengtao/Build_WRF")
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "
    return exe
