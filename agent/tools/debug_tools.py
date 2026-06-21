"""调试工具 — 读取本地文件、在远程服务器执行任意命令。"""

from __future__ import annotations

import json
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool

_V4_ROOT = Path(__file__).resolve().parent.parent.parent


@tool(name="read_file", show_result=True)
@log_tool("读取文件")
def _handle_read_file(path: str, max_lines: int | None = None) -> str:
    """读取项目目录下的本地文本文件。用于查看生成的配置文件、日志等内容。

    Args:
        path: 文件路径，相对于 V4 根目录（如 "configs/chengdu_1km/namelist.wps"）
        max_lines: 可选，限制返回行数，防止输出过长
    """
    try:
        target = (_V4_ROOT / path).resolve()
        # 安全限制：不允许读取 V4 目录之外的文件
        if not str(target).startswith(str(_V4_ROOT.resolve())):
            return json.dumps({"status": "failed", "error": "不允许读取 V4 目录之外的文件"}, ensure_ascii=False)

        if not target.exists():
            return json.dumps({"status": "failed", "error": f"文件不存在: {target}"}, ensure_ascii=False)
        if not target.is_file():
            return json.dumps({"status": "failed", "error": f"路径不是文件: {target}"}, ensure_ascii=False)

        content = target.read_text(encoding="utf-8")

        if max_lines is not None and max_lines > 0:
            lines = content.splitlines()
            if len(lines) > max_lines:
                content = "\n".join(lines[:max_lines]) + f"\n\n... (已截断，共 {len(lines)} 行，只显示前 {max_lines} 行)"

        return content
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


@tool(name="ssh_execute", show_result=True)
def _handle_ssh_execute(command: str, timeout: int = 300) -> str:
    """在远程服务器上执行任意 shell 命令。用于诊断、检查文件、查看日志等。

    调用前会通过 SSH 连接到已配置的远程服务器。
    已预设 WRF 运行所需的环境变量（LD_LIBRARY_PATH、PATH）。

    Args:
        command: 要执行的 shell 命令
        timeout: 超时秒数，默认 300（5 分钟）
    """
    from agent.output import start_tool, complete_tool, fail_tool
    cmd_display = command[:80] + "..." if len(command) > 80 else command
    display_name = f"SSH ({cmd_display})"
    start_tool(display_name)
    try:
        from app.services.ssh_skill_client import get_shared_client

        # 加载配置
        cfg_path = _V4_ROOT / "config" / "user_config.yaml"
        if not cfg_path.exists():
            return json.dumps({"status": "failed", "error": f"配置文件不存在: {cfg_path}"}, ensure_ascii=False)

        import yaml
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

        server_cfg = raw.get("server", {})
        wrf_cfg = raw.get("wrf", {})
        wrf_home = wrf_cfg.get("home", "/home/zuofengtao/Build_WRF")

        # SSH 连接
        ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
        exe = get_shared_client(ssh_alias)
        nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
        mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
        exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "

        # 执行命令
        ec, stdout, stderr = exe.execute(command, timeout=timeout)

        result = json.dumps({
            "status": "ok",
            "exit_code": ec,
            "stdout": stdout[-10000:] if stdout else "",
            "stderr": stderr[-5000:] if stderr else "",
        }, ensure_ascii=False)
        complete_tool(display_name)
        return result

    except Exception as e:
        fail_tool(display_name, str(e))
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


@tool(name="edit_source_file", show_result=True)
@log_tool("编辑代码文件")
def _handle_edit_source_file(path: str, old_string: str, new_string: str) -> str:
    """编辑项目中的 .py 源代码文件。用 old_string → new_string 做原子替换。

    受 allow_code_edit 配置开关控制（config/user_config.yaml → ai.allow_code_edit）。
    正式环境默认关闭，开启需显式设置 allow_code_edit: true。

    Args:
        path: 文件路径，相对于 V4 根目录（如 "app/functions/provider_wrf.py"）
        old_string: 要被替换的原文（必须精确匹配，唯一）
        new_string: 替换后的新内容
    """
    try:
        # 1. 检查配置开关
        cfg_path = _V4_ROOT / "config" / "user_config.yaml"
        if not cfg_path.exists():
            return json.dumps({"status": "failed", "error": "配置文件不存在"}, ensure_ascii=False)
        import yaml
        raw_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        allowed = raw_cfg.get("ai", {}).get("allow_code_edit", False)
        if not allowed:
            return json.dumps({
                "status": "failed",
                "error": "代码编辑功能已禁用。管理员需在 config/user_config.yaml 中设置 ai.allow_code_edit: true 以开启。",
            }, ensure_ascii=False)

        # 2. 路径安全校验
        target = (_V4_ROOT / path).resolve()
        if not str(target).startswith(str(_V4_ROOT.resolve())):
            return json.dumps({"status": "failed", "error": "不允许编辑 V4 目录之外的文件"}, ensure_ascii=False)
        if target.suffix != ".py":
            return json.dumps({"status": "failed", "error": f"只允许编辑 .py 文件: {target.suffix}"}, ensure_ascii=False)
        if not target.exists():
            return json.dumps({"status": "failed", "error": f"文件不存在: {target}"}, ensure_ascii=False)
        if not target.is_file():
            return json.dumps({"status": "failed", "error": f"路径不是文件: {target}"}, ensure_ascii=False)

        # 3. 读取当前内容
        content = target.read_text(encoding="utf-8")

        # 4. 检查 old_string 出现次数
        count = content.count(old_string)
        if count == 0:
            return json.dumps({"status": "failed", "error": "未找到匹配的 old_string"}, ensure_ascii=False)
        if count > 1:
            return json.dumps({
                "status": "failed",
                "error": f"old_string 匹配到 {count} 处，不是唯一匹配。请提供更多上下文"},
                ensure_ascii=False)

        # 5. 执行替换
        new_content = content.replace(old_string, new_string, 1)
        target.write_text(new_content, encoding="utf-8")

        return json.dumps({
            "status": "succeeded",
            "path": str(target),
        }, ensure_ascii=False)

    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


DEBUG_TOOLS = [
    _handle_read_file,
    _handle_ssh_execute,
    _handle_edit_source_file,
]
