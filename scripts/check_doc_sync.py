"""文档同步检查脚本。

检测代码变更是否对应更新了文档。在提交前运行。

用法：
    python scripts/check_doc_sync.py          # 比较 HEAD~1...HEAD
    python scripts/check_doc_sync.py --base main  # 比较 main...HEAD
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# ── CLAUDE.md 中的文档同步映射表 ─────────────────────────────────────

DOC_SYNC_RULES: list[tuple[list[str], str, str]] = [
    # (代码路径前缀, 对应文档路径, 说明)
    (["agent/tools/"], "docs/dev/03-agent-core.md", "工具层注册/定义变化"),
    (["agent/provider/"], "docs/dev/03-agent-core.md", "Provider 适配层变化"),
    (["agent/runtime.py", "agent/brain.py"], "docs/dev/03-agent-core.md", "大脑主循环变化"),
    (["app/functions/"], "docs/dev/04-app-layer.md", "功能函数增减"),
    (["config/user_config.yaml"], "docs/dev/07-configuration.md", "配置项变化"),
    (["frontend/src/"], "docs/dev/06-frontend.md", "UI 组件变化"),
    (["knowledge/"], "docs/dev/05-knowledge-base.md", "知识库结构变化"),
    (["requirements.txt", "main.py", "docs/dev/02-setup.md"], "docs/dev/02-setup.md", "环境依赖变化"),
    (["docs/"], "", "文档自身变更（无需额外同步）"),
]


def get_changed_files(base: str = "HEAD~1") -> list[str]:
    """获取自 base 以来变更的文件列表。"""
    try:
        result = subprocess.run(
            ["git", "diff", "--name-only", base, "HEAD"],
            capture_output=True, text=True, check=True,
            cwd=Path(__file__).resolve().parent.parent,
        )
        return [f.strip() for f in result.stdout.splitlines() if f.strip()]
    except subprocess.CalledProcessError:
        # Fallback: staged + unstaged diff
        try:
            result = subprocess.run(
                ["git", "status", "--short"],
                capture_output=True, text=True, check=True,
                cwd=Path(__file__).resolve().parent.parent,
            )
            files = []
            for line in result.stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
                # 格式: "XY filename"
                parts = line.split(maxsplit=1)
                if len(parts) == 2:
                    files.append(parts[1])
            return files
        except subprocess.CalledProcessError:
            return []


def check_sync(changed_files: list[str]) -> list[str]:
    """检查变更文件是否有对应的文档更新。返回警告列表。"""
    warnings: list[str] = []
    matched_docs: set[str] = set()

    for file in changed_files:
        for code_prefixes, doc_path, reason in DOC_SYNC_RULES:
            if not code_prefixes:
                continue
            if any(file.startswith(prefix) for prefix in code_prefixes):
                if doc_path:
                    matched_docs.add(doc_path)
                break  # 匹配到第一条规则即停止

    # 检查匹配到的文档是否确实有变更
    doc_files = set()
    for file in changed_files:
        if file.startswith("docs/"):
            doc_files.add(file)

    for doc in sorted(matched_docs):
        if doc not in doc_files and not any(
            f.startswith(doc.replace(".md", "")) for f in doc_files
        ):
            warnings.append(
                f"[需要检查] 代码变更涉及 {DOC_SYNC_RULES_MAP.get(doc, '')} 的对应文档:\n"
                f"    变更区域 → {doc}\n"
                f"    检测到 {doc} 未更新，请确认是否需要同步。"
            )

    return warnings


# 反向映射
DOC_SYNC_RULES_MAP: dict[str, str] = {}
for prefixes, doc_path, reason in DOC_SYNC_RULES:
    if doc_path:
        DOC_SYNC_RULES_MAP[doc_path] = reason


def main() -> int:
    base = "HEAD~1"
    if "--base" in sys.argv:
        idx = sys.argv.index("--base")
        if idx + 1 < len(sys.argv):
            base = sys.argv[idx + 1]

    print(f"[检查] 基准: {base}")
    changed = get_changed_files(base)

    if not changed:
        print("[结果] 未检测到文件变更或 git 仓库不可用。")
        return 0

    print(f"[变更] 检测到 {len(changed)} 个变更文件:")
    for f in changed:
        print(f"   • {f}")

    warnings = check_sync(changed)

    if warnings:
        print(f"\n[警告] {len(warnings)} 个文档可能需要更新:\n")
        for w in warnings:
            print(f"  {w}")
        print()
        return 1
    else:
        print("\n[结果] 所有文档同步检查通过。")
        return 0


if __name__ == "__main__":
    sys.exit(main())
