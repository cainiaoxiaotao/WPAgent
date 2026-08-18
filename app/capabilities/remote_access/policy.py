"""Remote command policy based on command lists and configured path roots."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any


@dataclass
class RemotePolicyDecision:
    """Result of validating one remote command."""

    allowed: bool
    reason: str = ""
    normalized_cwd: str = ""


def build_remote_case_root(
    remote_workspace_root: str,
    project_id: str,
    case_id: str,
) -> str:
    """Build the default remote directory for one SimulationCase."""
    root = PurePosixPath(remote_workspace_root)
    return str(root / "projects" / project_id / "cases" / case_id)


class RemoteCommandPolicy:
    """Validate commands before they execute through the shared SSH client."""

    allowed_commands = {
        # Directory and file inspection.
        "pwd", "cd", "ls", "find", "stat", "file", "du", "df", "tree",
        "realpath", "readlink", "test",
        # File operations inside configured roots.
        "mkdir", "rmdir", "touch", "cp", "mv", "rm", "ln", "chmod",
        # Text processing.
        "cat", "head", "tail", "grep", "sed", "awk", "cut", "paste",
        "tr", "sort", "uniq", "wc", "diff", "cmp", "tee", "xargs",
        "printf", "echo",
        # Archives.
        "tar", "zip", "unzip", "gzip", "gunzip", "bzip2", "bunzip2",
        "xz", "unxz",
        # Shells, interpreters, and environment setup.
        "bash", "sh", "python", "python3", "pip", "pip3", "perl", "ruby", "php",
        "source", "export", "env", "printenv", "which", "whereis",
        "module", "ulimit", "command",
        # Process and resource management.
        "ps", "top", "free", "uptime", "lsof", "sleep", "timeout",
        "nohup", "kill", "pkill", "killall",
        # Scientific data tools.
        "ncdump", "ncgen", "ncks", "ncrcat", "ncap2", "cdo", "wgrib",
        "wgrib2",
        # MPI and schedulers.
        "mpirun", "mpiexec", "qsub", "qstat", "qdel", "sbatch", "squeue",
        "sacct", "scontrol", "scancel",
        # WPS and WRF executables.
        "geogrid.exe", "ungrib.exe", "metgrid.exe", "real.exe", "wrf.exe",
        "ndown.exe",
        # Build tools used by configured scientific software.
        "make", "cmake",
        # Basic host information.
        "whoami", "hostname", "date",
    }

    forbidden_commands = {
        # Privilege and account management.
        "sudo", "su", "doas", "passwd", "useradd", "userdel", "usermod",
        "groupadd", "chown",
        # System services and power control.
        "systemctl", "service", "shutdown", "reboot", "poweroff", "halt",
        # Devices, filesystems, and swap.
        "mount", "umount", "fdisk", "parted", "mkfs", "mkswap", "swapon",
        "swapoff", "dd", "shred",
        # System package management.
        "apt", "apt-get", "yum", "dnf", "rpm", "pacman", "zypper", "snap",
        # Nested remote access and generic network transfer.
        "ssh", "scp", "sftp", "rsync", "telnet", "nc", "ncat", "socat",
        "curl", "wget",
    }

    forbidden_substrings = {
        "`",
        "$(",
        "| bash",
        "| sh",
        "/etc/",
        "/usr/",
        "/bin/",
        "/sbin/",
        "/root/",
    }

    _absolute_path = re.compile(
        r"(?<![\w.-])(/[A-Za-z0-9._~+/@%-][A-Za-z0-9._~+/@%*-]*)"
    )
    _url = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
    _split_segments = re.compile(r"\s*(?:\||&&|\|\||;)\s*")
    _env_assignment = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")

    def __init__(self, allowed_roots: list[str], default_cwd: str) -> None:
        """Create a policy from configured remote roots and a default cwd."""
        roots = {
            self._normalize_remote_path(path)
            for path in allowed_roots
            if path and PurePosixPath(path).is_absolute()
        }
        roots.discard("/")
        if not roots:
            raise ValueError("at least one absolute remote allowed root is required")
        self.allowed_roots = sorted(roots, key=len)
        self.default_cwd = self._normalize_remote_path(default_cwd)
        if not self._is_under_allowed_root(self.default_cwd):
            raise ValueError("default cwd is outside configured remote roots")

    def validate(self, command: str, cwd: str = ".") -> RemotePolicyDecision:
        """依次检查命令黑白名单、工作目录和命令中的可见路径。"""
        if not command or not command.strip():
            return RemotePolicyDecision(False, "command is required")
        if len(command) > 10000:
            return RemotePolicyDecision(False, "command too long")

        normalized_cwd = self.resolve_allowed_path(cwd)
        if normalized_cwd is None:
            return RemotePolicyDecision(False, "cwd is outside configured remote roots")

        lowered = command.lower()
        if any(token in lowered for token in ("$home", "${home}", "~/")):
            return RemotePolicyDecision(False, "dynamic home path is not allowed")
        forbidden_command = self._find_forbidden_command(command)
        if forbidden_command:
            return RemotePolicyDecision(
                False,
                f"forbidden command: {forbidden_command}",
            )
        for token in self.forbidden_substrings:
            if token in lowered:
                return RemotePolicyDecision(False, f"forbidden command pattern: {token}")

        segments = [s.strip() for s in self._split_segments.split(command) if s.strip()]
        for segment in segments:
            decision = self._validate_segment(segment, normalized_cwd)
            if decision is not None:
                return decision

        path_checked_command = self._strip_urls_for_path_scan(command)
        for path in self._absolute_path.findall(path_checked_command):
            normalized = self._normalize_remote_path(path)
            if self._is_single_segment_absolute_path(normalized):
                continue
            if not self._is_under_allowed_root(normalized):
                return RemotePolicyDecision(False, f"absolute path outside configured roots: {path}")

        return RemotePolicyDecision(True, normalized_cwd=normalized_cwd)

    def _find_forbidden_command(self, command: str) -> str:
        """查找命令链及 shell 参数中出现的黑名单命令。"""
        for name in self.forbidden_commands:
            pattern = rf"(?<![A-Za-z0-9_./-]){re.escape(name)}(?=$|[\s;&|])"
            if re.search(pattern, command, flags=re.IGNORECASE):
                return name
        return ""

    def _validate_segment(
        self,
        segment: str,
        normalized_cwd: str,
    ) -> RemotePolicyDecision | None:
        """Validate one pipeline or command-chain segment."""
        try:
            parts = shlex.split(segment, posix=True)
        except ValueError as exc:
            return RemotePolicyDecision(False, f"invalid shell syntax: {exc}")
        if not parts:
            return None

        executable_index = 0
        while (
            executable_index < len(parts)
            and self._env_assignment.match(parts[executable_index])
        ):
            executable_index += 1
        if executable_index >= len(parts):
            return RemotePolicyDecision(False, "command executable is missing")

        executable_token = parts[executable_index]
        executable = PurePosixPath(executable_token).name
        if executable in self.forbidden_commands:
            return RemotePolicyDecision(False, f"forbidden command: {executable}")
        if executable not in self.allowed_commands:
            executable_path = self._resolve_from(normalized_cwd, executable_token)
            if "/" not in executable_token or not self._is_under_allowed_root(executable_path):
                return RemotePolicyDecision(False, f"command not in allowlist: {executable}")

        for argument in parts[executable_index + 1:]:
            if argument == "/" or argument.startswith("/*"):
                return RemotePolicyDecision(False, "filesystem root path is not allowed")
            candidate = argument.split("=", 1)[-1] if "=" in argument else argument
            if ".." in PurePosixPath(candidate).parts:
                resolved = self._resolve_from(normalized_cwd, candidate)
                if not self._is_under_allowed_root(resolved):
                    return RemotePolicyDecision(
                        False,
                        f"relative path escapes configured roots: {argument}",
                    )
        return None

    def resolve_allowed_path(self, path: str = ".") -> str | None:
        """Resolve an absolute or relative path and enforce configured roots."""
        if not path or path == ".":
            normalized = self.default_cwd
        else:
            normalized = self._resolve_from(self.default_cwd, path)
        if not self._is_under_allowed_root(normalized):
            return None
        return normalized

    def _resolve_from(self, base: str, path: str) -> str:
        """Resolve one POSIX path against a known absolute base."""
        candidate = PurePosixPath(path)
        if candidate.is_absolute():
            return self._normalize_remote_path(str(candidate))
        return self._normalize_remote_path(str(PurePosixPath(base) / candidate))

    def _is_under_allowed_root(self, path: str) -> bool:
        """Return whether a normalized path belongs to any configured root."""
        return any(path == root or path.startswith(root + "/") for root in self.allowed_roots)

    @staticmethod
    def _is_single_segment_absolute_path(path: str) -> bool:
        """Ignore one-segment slash tokens often produced by code snippets."""
        parts = PurePosixPath(path).parts
        return len(parts) == 2 and parts[0] == "/"

    @classmethod
    def _strip_urls_for_path_scan(cls, command: str) -> str:
        """Remove URL tokens before scanning for remote absolute paths."""
        return cls._url.sub("URL", command)

    @staticmethod
    def _normalize_remote_path(path: str) -> str:
        """Normalize POSIX dot segments without touching the remote filesystem."""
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
    allowed_roots: list[str],
    default_cwd: str,
) -> dict[str, Any]:
    """Return a serializable policy decision for diagnostics and tests."""
    policy = RemoteCommandPolicy(allowed_roots, default_cwd)
    decision = policy.validate(command, cwd)
    return {
        "allowed": decision.allowed,
        "reason": decision.reason,
        "allowed_roots": policy.allowed_roots,
        "default_cwd": policy.default_cwd,
        "normalized_cwd": decision.normalized_cwd,
    }
