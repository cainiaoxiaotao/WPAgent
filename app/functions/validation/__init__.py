"""验证包 — WRF/PALM 输出数据完整性验证 (Level 1)。

设计原则:
  - 参数化: `validate_output(stage, trial_index, scope)` 覆盖多阶段
  - CLI 优先: 远程检查优先用命令行 (ncdump, ls, stat)，减少环境依赖
  - 可进化: 诊断规则 + 经验库双源，新问题 AI 解决后自动积累
  - 分层依赖: L1 通过 → L2 才能跑，hard check 在工具层强制执行
"""

from .remote_checks import run_remote_checks
from .local_checks import run_local_checks
from .diagnosis import diagnose
from .report import build_report
from .configs import STAGE_CONFIGS, get_stage_config
from .l2_checks import run_l2_checks
from .l3_checks import run_l3_checks
