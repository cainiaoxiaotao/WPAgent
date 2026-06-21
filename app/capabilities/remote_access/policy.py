"""受限远程命令策略。"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any


@dataclass
class RemotePolicyDecision:
    allowed: bool
    reason: str = ""
    normalized_cwd: str = ""


def build_remote_case_root(
    remote_workspace_root: str,
    project_id: str,
    case_id: str,
) -> str:
    """构建远程 case 根目录。"""
    root = PurePosixPath(remote_workspace_root)
    return str(root / "projects" / project_id / "cases" / case_id)


class RemoteCommandPolicy:
    """限制 LLM 可执行的远程命令范围。"""

    allowed_commands = {
        "pwd",
        "ls",
        "find",
        "du",
        "tail",
        "head",
        "grep",
        "cat",
        "ncdump",
        "test",
        "stat",
        "sort",
        "wc",
        "qstat",
        "squeue",
        "sacct",
        "whoami",
        "hostname",
        "date",
    }
    forbidden_commands = {
        "sudo",
        "su",
        "rm",
        "rmdir",
        "mv",
        "cp",
        "chmod",
        "chown",
        "kill",
        "pkill",
        "scp",
        "rsync",
        "ssh",
        "curl",
        "wget",
        "python",
        "python3",
        "perl",
        "ruby",
        "bash",
        "sh",
    }
    forbidden_substrings = {
        "`",
        "$(",
        ">",
        ">>",
        "<<",
        "| bash",
        "| sh",
        "&& bash",
        "&& sh",
        "/etc/",
        "/usr/",
        "/bin/",
        "/sbin/",
        "/root/",
    }
    _absolute_path = re.compile(r"(?<![\w.-])(/[A-Za-z0-9._~+/@%-][A-Za-z0-9._~+/@%-]*)")
    _split_segments = re.compile(r"\s*(?:\||&&|\|\||;)\s*")

    def __init__(self, remote_case_root: str) -> None:
        self.remote_case_root = self._normalize_remote_path(remote_case_root)

    def validate(self, command: str, cwd: str = ".") -> RemotePolicyDecision:
        """校验命令和 cwd 是否允许。"""
        if not command or not command.strip():
            return RemotePolicyDecision(False, "command is required")
        if len(command) > 2000:
            return RemotePolicyDecision(False, "command too long")

        normalized_cwd = self.resolve_under_case_root(cwd)
        if normalized_cwd is None:
            return RemotePolicyDecision(False, "cwd is outside remote case root")

        lowered = command.lower()
        for token in self.forbidden_substrings:
            if token in lowered:
                return RemotePolicyDecision(False, f"forbidden command pattern: {token}")

        segments = [s.strip() for s in self._split_segments.split(command) if s.strip()]
        for segment in segments:
            try:
                parts = shlex.split(segment, posix=True)
            except ValueError as exc:
                return RemotePolicyDecision(False, f"invalid shell syntax: {exc}")
            if not parts:
                continue
            executable = PurePosixPath(parts[0]).name
            if executable in self.forbidden_commands:
                return RemotePolicyDecision(False, f"forbidden command: {executable}")
            if executable not in self.allowed_commands:
                return RemotePolicyDecision(False, f"command not in allowlist: {executable}")

        for path in self._absolute_path.findall(command):
            if path == "/dev/null":
                continue
            normalized = self._normalize_remote_path(path)
            if not self._is_under_case_root(normalized):
                return RemotePolicyDecision(False, f"absolute path outside case root: {path}")

        return RemotePolicyDecision(True, normalized_cwd=normalized_cwd)

    def resolve_under_case_root(self, path: str = ".") -> str | None:
        """把相对路径解析到 case root 下。越界时返回 None。"""
        if not path or path == ".":
            return self.remote_case_root
        p = PurePosixPath(path)
        if p.is_absolute():
            normalized = self._normalize_remote_path(str(p))
        else:
            normalized = self._normalize_remote_path(str(PurePosixPath(self.remote_case_root) / p))
        if not self._is_under_case_root(normalized):
            return None
        return normalized

    def _is_under_case_root(self, path: str) -> bool:
        return path == self.remote_case_root or path.startswith(self.remote_case_root + "/")

    @staticmethod
    def _normalize_remote_path(path: str) -> str:
        parts: list[str] = []
        for part in PurePosixPath(path).parts:
            if part in ("", "."):
                continue
            if part == "/":
                parts = [""]
                continue
            if part == "..":
                if len(parts) > 1:
                    parts.pop()
                continue
            parts.append(part)
        if not parts:
            return "/"
        if parts[0] == "":
            return "/" + "/".join(parts[1:])
        return "/" + "/".join(parts)


def validate_remote_command(
    command: str,
    cwd: str,
    remote_workspace_root: str,
    project_id: str,
    case_id: str,
) -> dict[str, Any]:
    case_root = build_remote_case_root(remote_workspace_root, project_id, case_id)
    decision = RemoteCommandPolicy(case_root).validate(command, cwd)
    return {
        "allowed": decision.allowed,
        "reason": decision.reason,
        "remote_case_root": case_root,
        "normalized_cwd": decision.normalized_cwd,
    }
