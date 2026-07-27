"""Python 代码执行工具 — 在 AI agent 内部运行用户提供的 Python 代码。

设计:
  - exec(code, ns) + StringIO 捕获 stdout
  - 预导入 numpy, xarray, scipy, pandas 等科学计算库
  - 运行时不阻断流程，结果以字符串返回
  - 用于 ad-hoc 分析（绘图前快速验证、自定义指标计算等）

安全说明:
  - 此工具由 AI agent 自主调用，非面向用户 REPL
  - 代码运行在 agent 进程内，可访问文件系统
  - 不使用 multiprocessing 超时（后续按需添加）
"""

from __future__ import annotations

from agent.output import info
import io
import json
import posixpath
import shlex
import sys
import traceback
from pathlib import Path
from typing import Any

from agno.tools import tool
from agent.output import log_tool
from agent.records.simulation_records import new_artifact_id
from agent.services.artifact_service import get_artifact_payload
from app.common.artifact import ArtifactManager
from app.common.state import StateManager


# ── 预导入命名空间 ──────────────────────────────────────────────────────────

_NAMESPACE = {
    "np": __import__("numpy", globals=__import__),
    "xr": __import__("xarray"),
    "pd": __import__("pandas"),
    "plt": __import__("matplotlib.pyplot"),
    "Path": __import__("pathlib").Path,
    "json": __import__("json"),
    "re": __import__("re"),
    "os": __import__("os"),
}

# 尝试导入 scipy（可选依赖）
try:
    _NAMESPACE["scipy"] = __import__("scipy")
    _NAMESPACE["sp_stats"] = __import__("scipy.stats")
    _NAMESPACE["sp_signal"] = __import__("scipy.signal")
except ImportError:
    pass

# ── Matplotlib 中文字体配置 ─────────────────────────────────────────────────
# Microsoft YaHei 放首位（它自带优良拉丁字形，不影响英文显示），
# 确保中文标签不出现空心方框。AI 默认使用英文标题/标签。
_matplotlib_mod = __import__("matplotlib")
_matplotlib_mod.rcParams['font.sans-serif'] = (
    ['Microsoft YaHei', 'SimHei']
    + _matplotlib_mod.rcParams['font.sans-serif']
)
_matplotlib_mod.rcParams['axes.unicode_minus'] = False


EXECUTE_PYTHON_SCHEMA = {
    "type": "object",
    "properties": {
        "code": {
            "type": "string",
            "description": "要执行的 Python 代码，支持多行。\n"
                           "预导入: np (numpy), xr (xarray), pd (pandas), plt (matplotlib), "
                           "Path, json, re, os, scipy (如可用)",
        },
    },
    "required": ["code"],
}


def _safe_exec(code: str, ns: dict) -> str:
    """安全执行 Python 代码并捕获输出。

    Returns:
        stdout 输出，或 (no output) / 错误信息
    """
    stdout_capture = io.StringIO()
    old_stdout = sys.stdout

    try:
        sys.stdout = stdout_capture
        exec(code, ns)
        output = stdout_capture.getvalue()
        return output if output else "(no output)"
    except Exception:
        return traceback.format_exc()
    finally:
        sys.stdout = old_stdout


@tool(name="execute_python", show_result=True)
@log_tool("执行 Python 代码")
def _handle_execute_python(
    code: str,
    optimization_workdir: str = "",
) -> str:
    """在本地执行 Python 代码并返回输出。

    用途:
      - 快速数据验证和探索性分析
      - 自定义指标计算（超越预定义工具的范围）
      - 绘图前的数据视图检查
      - 验证批量结果的统计特征

    持久产物规则:
      - Python 生成的图片、表格、脚本摘要或分析结果先写入当前 SimulationCase。
      - 持久文件生成后必须调用 publish_artifact，不能直接返回裸路径。
      - 禁止把持久产物写入全局 data/plots 或系统临时目录。

    环境:
      - 预导入: np, xr, pd, plt, Path, json, re, os, scipy
      - 当前目录: V4 项目根目录
      - 可以访问 data/ 目录下的所有文件
    """
    # info("[tool calling]: execute_python")
    if not code or not code.strip():
        return "错误: 代码不能为空"

    namespace = dict(_NAMESPACE)
    if optimization_workdir:
        managed_path = namespace["Path"](optimization_workdir)
        managed_path.mkdir(parents=True, exist_ok=True)
        namespace["optimization_workdir"] = managed_path
    return _safe_exec(code, namespace)


# 把 JSON 数组参数解析为字符串列表。
def _parse_string_list(raw: str, field_name: str) -> list[str]:
    try:
        value: Any = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} 必须是有效 JSON array。") from exc
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{field_name} 必须是非空字符串组成的 JSON array。")
    return [item.strip() for item in value]


# 把 LLM 传入的本地源路径解析为真实文件系统路径，支持绝对路径、V4 相对路径和 SimulationCase 相对路径。
def _resolve_publish_source_path(
    raw_path: str,
    case_dir: Path,
) -> Path:
    text = str(raw_path or "").strip()
    if not text:
        raise ValueError("source_paths_json 不能包含空路径。")
    source_path = Path(text)
    candidates: list[Path] = []
    if source_path.is_absolute():
        candidates.append(source_path)
    else:
        v4_root = Path(__file__).resolve().parents[3]
        candidates.extend([
            Path.cwd() / source_path,
            v4_root / source_path,
            case_dir / source_path,
        ])
    seen: set[str] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if resolved.exists():
            return resolved
    return candidates[0].resolve()


@tool(name="publish_artifact", show_result=True)
@log_tool(
    "发布 Artifact",
    log_fields=(
        "project_id",
        "conversation_id",
        "simulation_case_id",
        "artifact_type",
    ),
)
def _handle_publish_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_type: str,
    source_paths_json: str,
    workflow_step_id: str = "",
    name: str = "",
    description: str = "",
    category: str = "",
    input_artifact_ids_json: str = "[]",
    remote_target_path: str = "",
) -> str:
    """把当前 SimulationCase 中生成的文件发布为不可覆盖的 Artifact。

    `source_paths_json` 必须列出当前 SimulationCase 下已经生成的文件或目录。
    本工具会复制到 `artifacts/{category}/{artifact_id}/`，计算内容指纹并返回
    可直接用于前端 Markdown 的稳定 `content_urls`。已有 Artifact 永不覆盖。
    如果传入 `remote_target_path`，源路径必须只有一个本地文件；工具会把该文件
    上传到远程目标，并为 Artifact 追加 `remote_file` 位置，供 run_palm 等工具使用。
    `optimization_bundle` 目录会自动发布为完整 ZIP 和内容清单，不要删减目录
    或只发布汇总文件来规避路径问题。
    """
    try:
        paths = _parse_string_list(source_paths_json, "source_paths_json")
        case_dir = StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
        ).resolve()
        resolved_paths = [
            _resolve_publish_source_path(path, case_dir)
            for path in paths
        ]
        input_artifact_ids = _parse_string_list(
            input_artifact_ids_json,
            "input_artifact_ids_json",
        ) if input_artifact_ids_json.strip() != "[]" else []
        remote_target_path = remote_target_path.strip()
        remote_location: dict[str, str] | None = None
        remote_publish_metadata: dict[str, str] | None = None
        if remote_target_path:
            if len(resolved_paths) != 1:
                raise ValueError("remote_target_path 只能与单个源文件一起使用。")
            source_path = resolved_paths[0]
            if not source_path.is_file():
                raise ValueError(
                    "remote_target_path 只能发布本地文件，不能发布目录或不存在路径: "
                    f"{source_path}"
                )
            import yaml

            from app.services.ssh_skill_client import get_shared_client

            cfg_path = Path(__file__).resolve().parents[3] / "config" / "user_config.yaml"
            user_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            server_cfg = user_cfg.get("server", {})
            ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
            wrf_home = str(user_cfg.get("wrf", {}).get("home", "")).rstrip("/")
            remote_case_root = (
                f"{wrf_home}/projects/{project_id}/cases/{simulation_case_id}"
                if wrf_home
                else ""
            )
            if (
                not remote_case_root
                or remote_target_path != remote_case_root
                and not remote_target_path.startswith(remote_case_root + "/")
            ):
                raise ValueError(
                    "remote_target_path 必须位于远程 SimulationCase 目录下: "
                    f"{remote_case_root}/"
                )
            remote_parent = posixpath.dirname(remote_target_path)
            if not remote_parent:
                raise ValueError("remote_target_path 必须包含远程目录。")
            exe = get_shared_client(ssh_alias)
            mkdir_ec, mkdir_out, mkdir_err = exe.execute(
                f"mkdir -p {shlex.quote(remote_parent)}"
            )
            if mkdir_ec != 0:
                raise RuntimeError(
                    f"远程 Artifact 目录创建失败: {mkdir_err or mkdir_out}"
                )
            if not exe.upload_file(str(source_path), remote_target_path):
                raise RuntimeError(f"远程 Artifact 上传失败: {remote_target_path}")
            remote_location = {"kind": "remote_file", "path": remote_target_path}
            remote_publish_metadata = {
                "target_path": remote_target_path,
                "source_path": str(source_path),
            }
        artifact_id = new_artifact_id()
        artifact = ArtifactManager.publish_local_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
            resolved_paths,
            name=name or artifact_id,
            description=description,
            artifact_type=artifact_type,
            workflow_step_id=workflow_step_id or None,
            category=category or artifact_type,
            source={
                "tool": "publish_artifact",
                "input_artifact_ids": input_artifact_ids,
            },
            metadata={"input_artifact_ids": input_artifact_ids},
            restrict_sources_to_case=True,
        )
        if remote_location:
            locations = list(artifact.locations)
            if remote_location not in locations:
                locations.append(remote_location)
            metadata = dict(artifact.metadata or {})
            metadata["remote_publish"] = remote_publish_metadata or {}
            artifact = ArtifactManager.update_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact.artifact_id,
                {"locations": locations, "metadata": metadata},
            )
        payload = get_artifact_payload(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact.artifact_id,
        )
        return json.dumps(
            {"status": "succeeded", "artifact": payload},
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps(
            {
                "status": "failed",
                "error": str(exc),
                "error_type": exc.__class__.__name__,
            },
            ensure_ascii=False,
        )


# ── 工具列表导出 ─────────────────────────────────────────────────────────────

EXECUTION_TOOLS = [
    _handle_execute_python,
    _handle_publish_artifact,
]
