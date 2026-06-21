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

import io
import sys
import traceback

from agno.tools import tool
from agent.output import log_tool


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
def _handle_execute_python(code: str) -> str:
    """在本地执行 Python 代码并返回输出。

    用途:
      - 快速数据验证和探索性分析
      - 自定义指标计算（超越预定义工具的范围）
      - 绘图前的数据视图检查
      - 验证批量结果的统计特征

    环境:
      - 预导入: np, xr, pd, plt, Path, json, re, os, scipy
      - 当前目录: V4 项目根目录
      - 可以访问 data/ 目录下的所有文件
    """
    if not code or not code.strip():
        return "错误: 代码不能为空"

    return _safe_exec(code, dict(_NAMESPACE))


# ── 工具列表导出 ─────────────────────────────────────────────────────────────

EXECUTION_TOOLS = [
    _handle_execute_python,
]
