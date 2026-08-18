"""provider_data — 气象数据源检查与上传。

逻辑：
1. 检查远程服务器是否存在 ERA5 数据
2. 如果远程没有，检查本地路径
3. 如果本地有，上传到远程
4. 如果都没有，返回提示信息告知用户如何下载
"""

from __future__ import annotations

import json
from pathlib import Path

from agent.events import emit


def check_data_source(data_type: str = "ERA5") -> dict:
    """检查数据源可用性: 远程 → 本地 → 提示下载。

    Args:
        data_type: 数据类型，目前支持 "ERA5"

    Returns:
        dict — {
            "status": "ok" | "uploaded" | "local_only" | "missing",
            "remote_path": str,
            "local_path": str,
            "remote_count": int,
            "local_count": int,
            "message": str,
            "action_needed": str  # "none" | "upload" | "download"
        }
    """
    config = _read_config()
    data_cfg = config.get("data", {})
    remote_path = data_cfg.get("remote_path", "")
    local_path = data_cfg.get("local_path", "")

    remote_count = _count_remote_files(remote_path)
    local_count = _count_local_files(local_path) if local_path else 0

    if remote_count > 0:
        return {
            "status": "ok",
            "remote_path": remote_path,
            "local_path": local_path,
            "remote_count": remote_count,
            "local_count": local_count,
            "message": f"{data_type} 数据已就绪，远程服务器 {remote_path} 上有 {remote_count} 个文件",
            "action_needed": "none",
        }

    if local_count > 0:
        return {
            "status": "local_only",
            "remote_path": remote_path,
            "local_path": local_path,
            "remote_count": 0,
            "local_count": local_count,
            "message": f"远程无数据，本地 {local_path} 有 {local_count} 个文件，可上传",
            "action_needed": "upload",
        }

    return {
        "status": "missing",
        "remote_path": remote_path,
        "local_path": local_path,
        "remote_count": 0,
        "local_count": 0,
        "message": f"远程和本地均未找到 {data_type} 数据。请手动下载后放到 {local_path} 或上传到 {remote_path}",
        "action_needed": "download",
        "download_hint": (
            f"下载地址: https://cds.climate.copernicus.eu/\n"
            f"文件命名规则: 2d_YYYYMMDD_1.grib, 3d_YYYYMMDD_1.grib\n"
            f"下载后放到: {local_path}"
        ),
    }


def upload_to_remote(
    data_type: str = "ERA5",
    file_names: list[str] | None = None,
) -> dict:
    """将本地数据上传到远程服务器。

    Returns:
        dict — {"status": "ok" | "failed", "uploaded": int, "message": str}
    """
    config = _read_config()
    data_cfg = config.get("data", {})
    remote_path = data_cfg.get("remote_path", "")
    local_path = data_cfg.get("local_path", "")

    if not local_path or not _count_local_files(local_path):
        return {"status": "failed", "uploaded": 0, "message": f"本地路径无数据: {local_path}"}

    try:
        exe, _ = _connect()
    except Exception as e:
        return {"status": "failed", "uploaded": 0, "message": f"SSH 连接失败: {e}"}

    # 在远程创建目录
    exe.execute(f"mkdir -p {remote_path}")

    # 上传所有 grib 文件
    local_dir = Path(local_path)
    grib_files = list(local_dir.glob("*.grib")) + list(local_dir.glob("*.grb"))
    if not grib_files:
        grib_files = list(local_dir.glob("*"))
    if not grib_files:
        return {"status": "failed", "uploaded": 0, "message": f"本地路径未找到任何数据文件: {local_path}"}
    if file_names:
        invalid_names = [
            name
            for name in file_names
            if not isinstance(name, str)
            or not name
            or Path(name).name != name
        ]
        if invalid_names:
            return {
                "status": "failed",
                "uploaded": 0,
                "message": "file_names 只能包含不带目录的文件名",
                "invalid_file_names": invalid_names,
            }
        available = {
            path.name: path
            for path in grib_files
            if path.is_file()
        }
        missing = [name for name in file_names if name not in available]
        if missing:
            return {
                "status": "failed",
                "uploaded": 0,
                "message": "部分指定文件在本地数据目录中不存在",
                "missing_file_names": missing,
            }
        grib_files = [available[name] for name in dict.fromkeys(file_names)]

    uploaded = 0
    total_files = len(grib_files)
    errors = []

    emit("upload_start", {
        "file_count": total_files, "total_bytes": 0,
        "message": f"上传 {total_files} 个气象数据文件到远程",
    })

    for i, f in enumerate(grib_files):
        if f.is_file():
            try:
                fsize = f.stat().st_size
                exe.upload_file(str(f), f"{remote_path}/{f.name}")
                uploaded += 1
                emit("upload_progress", {
                    "transferred": i + 1, "total": total_files,
                    "percent": round((i + 1) / total_files * 100, 1),
                    "current_file": f.name,
                })
            except Exception as e:
                errors.append(f"{f.name}: {e}")

    emit("upload_progress", {
        "transferred": total_files, "total": total_files, "percent": 100,
        "done": True,
    })

    msg = f"成功上传 {uploaded}/{len(grib_files)} 个文件到 {remote_path}"
    if errors:
        msg += f"，{len(errors)} 个失败: {errors[0]}"

    return {
        "status": "ok" if uploaded > 0 else "failed",
        "uploaded": uploaded,
        "total": len(grib_files),
        "remote_path": remote_path,
        "message": msg,
        "errors": errors if errors else None,
    }


# ── 内部 ───────────────────────────────────────────────────────────────


def _read_config() -> dict:
    """读取 user_config.yaml。"""
    cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    if not cfg_path.exists():
        raise RuntimeError(f"配置文件不存在: {cfg_path}")
    try:
        import yaml
        return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except ImportError:
        import json
        return json.loads(cfg_path.read_text(encoding="utf-8"))


def _connect():
    """建立 SSH 连接（复用 provider_wrf 的 _connect 模式）。"""
    from app.services.ssh_skill_client import get_shared_client

    cfg = _read_config()
    server_cfg = cfg.get("server", {})

    exe = get_shared_client()
    exe._env = ""

    class _Srv:
        pass
    srv = _Srv()
    srv.connection = _Srv()
    srv.connection.username = server_cfg.get("username", "user")
    srv.connection.host = server_cfg.get("host", "example.host")
    return exe, srv


def _count_remote_files(remote_path: str) -> int:
    """统计远程路径下的数据文件数。"""
    if not remote_path:
        return 0
    try:
        exe, _ = _connect()
        _, out, _ = exe.execute(f"ls {remote_path}/*.grib 2>/dev/null | wc -l")
        return int(out.strip()) if out.strip().isdigit() else 0
    except Exception:
        return 0


def _count_local_files(local_path: str) -> int:
    """统计本地路径下的数据文件数。"""
    p = Path(local_path)
    if not p.exists():
        return 0
    count = 0
    for ext in ("*.grib", "*.grb", "*.nc"):
        count += len(list(p.glob(ext)))
    # 如果 grib/nc 没找到，仅统计文件总数
    if count == 0:
        count = sum(1 for f in p.iterdir() if f.is_file()) if p.exists() else 0
    return count
