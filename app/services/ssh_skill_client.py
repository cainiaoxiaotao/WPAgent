"""SshSkillClient — Paramiko 长连接封装。

直接从 config/user_config.yaml 读取服务器和认证信息。所有 execute()、
upload_file()、download_file() 复用同一连接，不依赖本机 ~/.ssh/config。

用法：
    exe = get_shared_client()
    exe.execute("echo hello")
    exe.upload_file(Path("local.txt"), "/remote/path.txt")
    exe.download_file("/remote/file", Path("local"))
"""

from __future__ import annotations

import os
import socket
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

import paramiko
import yaml

from agent.output import info


_V4_ROOT = Path(__file__).resolve().parents[2]
_USER_CONFIG_PATH = _V4_ROOT / "config" / "user_config.yaml"


def _os_local_path(path: Path) -> str:
    """返回可供本机文件 API 使用的路径，兼容 Windows 长路径。"""
    resolved = str(path.resolve())
    if os.name == "nt" and not resolved.startswith("\\\\?\\"):
        return "\\\\?\\" + resolved
    return resolved


def _remote_target(username: str, host: str) -> str:
    """Format the remote identity without exposing authentication secrets."""
    return f"{username or 'unknown'}@{host or 'unknown'}"


def _remote_port(port: int) -> str:
    """Only show the SSH port when it differs from the default port."""
    return f" port={port}" if port != 22 else ""


def _value(config: Any, key: str, default: Any = None) -> Any:
    """从字典或配置对象读取一个字段。"""
    value = getattr(config, key, None)
    if value is None and hasattr(config, "get"):
        value = config.get(key)
    return default if value is None else value


def _normalize_server_config(config: Any) -> dict[str, Any]:
    """校验并标准化 user_config.yaml 中的 server 配置。"""
    host = str(_value(config, "host", "")).strip()
    username = str(_value(config, "username", "")).strip()
    port = int(_value(config, "port", 22))
    auth_type = str(_value(config, "auth_type", "key")).strip().lower()
    password = str(_value(config, "password", ""))
    identity_file = str(_value(config, "identity_file", "")).strip()

    if not host:
        raise RuntimeError("SSH 配置缺少 server.host")
    if not username:
        raise RuntimeError("SSH 配置缺少 server.username")
    if port < 1 or port > 65535:
        raise RuntimeError("SSH 配置 server.port 必须在 1～65535 之间")
    if auth_type not in {"password", "key"}:
        raise RuntimeError("SSH 配置 server.auth_type 只能是 password 或 key")
    if auth_type == "password" and not password:
        raise RuntimeError("密码认证需要填写 server.password")

    if identity_file:
        expanded = Path(os.path.expandvars(os.path.expanduser(identity_file)))
        if not expanded.is_absolute():
            expanded = (_V4_ROOT / expanded).resolve()
        identity_file = str(expanded)

    return {
        "host": host,
        "port": port,
        "username": username,
        "auth_type": auth_type,
        "password": password,
        "identity_file": identity_file,
    }


def _load_server_config(
    config_path: str | Path = _USER_CONFIG_PATH,
) -> dict[str, Any]:
    """从 WPAgent 唯一用户配置文件读取 SSH 连接信息。"""
    path = Path(config_path)
    if not path.is_file():
        raise RuntimeError(f"配置文件不存在: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    server = raw.get("server")
    if not isinstance(server, dict):
        raise RuntimeError("user_config.yaml 缺少 server 配置块")
    return _normalize_server_config(server)


class SshSkillClient:
    """Paramiko 长连接 SSH 客户端。

    替代 ssh-skill 子进程方案。内部维护单一 Paramiko SSHClient 连接，
    所有 execute() 复用同一连接。连接断开自动重连。
    """

    def __init__(self) -> None:
        self._host = ""
        self._port = 22
        self._username = ""
        self._auth_type = ""
        self._connection_config: dict[str, Any] | None = None
        self._home_dir = ""
        self._cwd = "."
        self._connected = False
        self._client: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._env = ""  # prepended to every command
        self._reconnect_attempts = 2
        self._last_transfer_error = ""

    # ── 属性 ──────────────────────────────────────────────────────────────

    @property
    def connected(self) -> bool:
        return self._connected and self._transport_alive()

    @property
    def host(self) -> str:
        return self._host

    @property
    def cwd(self) -> str:
        return self._cwd

    @property
    def last_transfer_error(self) -> str:
        """Return the latest upload/download error for caller diagnostics."""
        return self._last_transfer_error

    # ── 连接管理 ──────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "host": self._host,
            "port": self._port,
            "username": self._username,
            "auth_type": self._auth_type,
            "home_dir": self._home_dir,
            "cwd": self._cwd,
        }

    def connect(self, config: Any) -> dict[str, Any]:
        """使用 user_config.yaml 的 server 配置建立连接。"""
        self.disconnect()
        normalized = _normalize_server_config(config)
        host = normalized["host"]
        port = normalized["port"]
        username = normalized["username"]
        auth_type = normalized["auth_type"]

        self._host = host
        self._port = port
        self._username = username
        self._auth_type = auth_type
        self._connection_config = normalized

        target = _remote_target(username, host)
        try:
            self._connect_paramiko(
                hostname=host,
                port=port,
                username=username,
                auth_type=auth_type,
                password=normalized["password"],
                identity_file=normalized["identity_file"],
            )
            self._detect_home()
            self._connected = True
            self._cwd = self._home_dir
        except Exception as exc:
            info(
                f"[REMOTE] action=connect target={target}{_remote_port(port)} "
                f"status=failed error={str(exc)!r}"
            )
            raise
        info(
            f"[REMOTE] action=connect target={target}{_remote_port(port)} "
            "status=success"
        )
        return self.status()

    def disconnect(self) -> None:
        """关闭 SSH 连接。"""
        was_connected = self._connected
        target = _remote_target(self._username, self._host)
        port = self._port
        if self._sftp:
            try:
                self._sftp.close()
            except Exception:
                pass
            self._sftp = None
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None
        self._connected = False
        if was_connected:
            info(
                f"[REMOTE] action=disconnect target={target}{_remote_port(port)} "
                "status=success"
            )

    # ── SSH 命令执行 ───────────────────────────────────────────────────────

    def execute(self, command: str, cwd: str = "", timeout: int = 300) -> tuple[int, str, str]:
        """在远程服务器执行命令。

        Returns:
            (exit_code, stdout, stderr)
        """
        self._ensure_connected()

        work_dir = cwd or self._cwd or self._home_dir
        full_cmd = f"cd {work_dir} && {self._env}{command}"

        # SSH 长连接复用：所有 execute() 走同一 Paramiko 连接
        try:
            _, stdout, stderr = self._client.exec_command(full_cmd)

            channel = stdout.channel
            channel.settimeout(timeout)

            stdout_text = stdout.read().decode("utf-8", errors="replace")
            stderr_text = stderr.read().decode("utf-8", errors="replace")
            exit_code = channel.recv_exit_status()

            return exit_code, stdout_text, stderr_text

        except socket.timeout:
            return -1, "", f"timeout after {timeout}s"
        except Exception as e:
            return -1, "", str(e)

    # ── 文件传输 ──────────────────────────────────────────────────────────

    def ensure_directory(self, remote_path: str) -> str:
        """Create an absolute remote directory recursively through SFTP."""
        self._ensure_connected()
        self._ensure_sftp()
        path = PurePosixPath(remote_path)
        if not path.is_absolute():
            raise ValueError("remote directory must be an absolute path")

        current = PurePosixPath("/")
        for part in path.parts:
            if part == "/":
                continue
            current /= part
            current_text = str(current)
            try:
                self._sftp.stat(current_text)
            except IOError:
                try:
                    self._sftp.mkdir(current_text, mode=0o755)
                except IOError:
                    # A concurrent creator may have created it after stat().
                    self._sftp.stat(current_text)
        return str(path)

    def upload_file(self, local: Path, remote_path: str, progress_callback=None) -> bool:
        """上传本地文件到远程路径。

        Args:
            local: 本地文件路径
            remote_path: 远程目标路径
            progress_callback: 可选进度回调, 签名 callback(transferred, total)
        """
        self._ensure_connected()
        self._ensure_sftp()
        self._last_transfer_error = ""
        try:
            self._sftp.put(str(local), remote_path, callback=progress_callback)
            return True
        except Exception as exc:
            self._last_transfer_error = f"{type(exc).__name__}: {exc}"
            info(
                f"[REMOTE] action=upload status=failed remote={remote_path!r} "
                f"local={str(local)!r} error={self._last_transfer_error!r}"
            )
            return False

    def download_file(self, remote_path: str, local: Path, progress_callback=None) -> bool:
        """下载远程文件到本地路径。

        Args:
            remote_path: 远程文件路径
            local: 本地目标路径
            progress_callback: 可选进度回调, 签名 callback(transferred, total)
        """
        local.parent.mkdir(parents=True, exist_ok=True)
        temp_dir = _V4_ROOT / "data" / "tmp" / "ssh_downloads"
        temp_dir.mkdir(parents=True, exist_ok=True)
        part_path = temp_dir / f"{uuid.uuid4().hex}_{local.name}.part"
        self._last_transfer_error = ""
        errors: list[str] = []

        for attempt in range(1, 4):
            try:
                if attempt > 1:
                    self._reconnect()
                self._ensure_connected()
                self._ensure_sftp()
                remote_size = int(self._sftp.stat(remote_path).st_size)
                if remote_size <= 0:
                    raise ValueError(f"remote file is empty: {remote_path}")

                if part_path.exists():
                    part_path.unlink()

                # SFTP 下载加 300s 超时，防止大文件卡死。
                channel = self._sftp.get_channel()
                if channel and hasattr(channel, "settimeout"):
                    channel.settimeout(300)
                self._sftp.get(
                    remote_path,
                    _os_local_path(part_path),
                    callback=progress_callback,
                )

                local_size = part_path.stat().st_size if part_path.exists() else 0
                if local_size != remote_size:
                    raise IOError(
                        f"download size mismatch: remote={remote_size}, local={local_size}"
                    )

                os.replace(_os_local_path(part_path), _os_local_path(local))
                info(
                    f"[REMOTE] action=download status=success remote={remote_path!r} "
                    f"local={str(local)!r} bytes={remote_size}"
                )
                return True
            except Exception as exc:
                self._last_transfer_error = f"{type(exc).__name__}: {exc}"
                errors.append(f"attempt {attempt}: {self._last_transfer_error}")
                try:
                    self._sftp = None
                except Exception:
                    pass
                info(
                    f"[REMOTE] action=download status=failed attempt={attempt} "
                    f"remote={remote_path!r} local={str(local)!r} "
                    f"error={self._last_transfer_error!r}"
                )

        if part_path.exists() and part_path.stat().st_size == 0:
            part_path.unlink()
        self._last_transfer_error = "; ".join(errors)
        return False

    def upload_directory(self, local_dir: Path, remote_dir: str) -> bool:
        """递归上传整个目录。"""
        self._ensure_connected()
        self._ensure_sftp()
        try:
            self._sftp.mkdir(remote_dir, mode=0o755)
        except IOError:
            pass
        try:
            for entry in local_dir.rglob("*"):
                if entry.is_file():
                    rel = entry.relative_to(local_dir)
                    remote_file = f"{remote_dir}/{rel.as_posix()}"
                    parent = str(Path(remote_file).parent)
                    try:
                        self._sftp.mkdir(parent, mode=0o755)
                    except IOError:
                        pass
                    self._sftp.put(str(entry), remote_file)
            return True
        except Exception:
            return False

    # ── 便捷方法 ──────────────────────────────────────────────────────────

    def file_exists(self, remote_path: str) -> bool:
        """检查远程文件是否存在。"""
        self._ensure_connected()
        self._ensure_sftp()
        try:
            self._sftp.stat(remote_path)
            return True
        except FileNotFoundError:
            return False
        except Exception:
            ec, out, _ = self.execute(f"test -f {remote_path} && echo EXISTS || echo MISSING")
            return "EXISTS" in out

    def read_tail(self, remote_path: str, lines: int = 50) -> str:
        """读取远程文件末尾 N 行。"""
        ec, out, err = self.execute(f"tail -n {lines} {remote_path}")
        return out if ec == 0 else err

    def get_process_status(self, pid: int) -> str:
        """检查远程进程是否在运行。"""
        ec, out, _ = self.execute(f"ps -p {pid} -o pid= 2>/dev/null | wc -l")
        count = int(out.strip()) if out.strip().isdigit() else 0
        return "running" if count > 0 else "done"

    def kill_process(self, pid: int) -> bool:
        """终止远程进程。"""
        ec, _, _ = self.execute(f"kill {pid} 2>/dev/null")
        return ec == 0

    def list_output_files(self, remote_dir: str, pattern: str = "*") -> list[str]:
        """列出远程目录中匹配模式的文件。"""
        ec, out, _ = self.execute(
            f"find {remote_dir} -name '{pattern}' -type f 2>/dev/null | sort"
        )
        return [l.strip() for l in out.strip().split("\n") if l.strip()]

    # ── 内部方法 ─────────────────────────────────────────────────────────

    def _connect_paramiko(
        self,
        hostname: str,
        port: int,
        username: str,
        auth_type: str,
        password: str = "",
        identity_file: str = "",
    ):
        """建立 Paramiko SSH 连接。"""
        self._client = paramiko.SSHClient()
        self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        kwargs: dict[str, Any] = {
            "hostname": hostname,
            "port": port,
            "username": username,
            "timeout": 30,
            "compress": True,
        }
        if auth_type == "password":
            kwargs["password"] = password
            kwargs["look_for_keys"] = False
            kwargs["allow_agent"] = False
        else:
            if identity_file:
                if not Path(identity_file).is_file():
                    raise RuntimeError(f"SSH 私钥不存在: {identity_file}")
                kwargs["key_filename"] = identity_file
            kwargs["look_for_keys"] = True
            kwargs["allow_agent"] = True

        self._client.connect(**kwargs)
        self._sftp = self._client.open_sftp()

    def _detect_home(self):
        """探测远程 home 目录。"""
        try:
            _, stdout, _ = self._client.exec_command("echo $HOME", timeout=10)
            out = stdout.read().decode("utf-8", errors="replace").strip()
            self._home_dir = out if out else "/home"
        except Exception:
            self._home_dir = "/home"

    def _transport_alive(self) -> bool:
        """检查底层 SSH 传输是否存活。"""
        if not self._client:
            return False
        try:
            transport = self._client.get_transport()
            if not transport or not transport.is_active():
                return False
            transport.send_ignore()
            return True
        except Exception:
            return False

    def _ensure_connected(self):
        """确保连接存活，断开则自动重连。"""
        if not self._connected or not self._transport_alive():
            self._reconnect()
        if not self._connected:
            raise RuntimeError("SSH 连接不可用")

    def _ensure_sftp(self):
        """确保 SFTP 通道可用。"""
        if not self._sftp:
            if self._client:
                self._sftp = self._client.open_sftp()

    def _reconnect(self):
        """自动重连。"""
        if self._connection_config is None:
            raise RuntimeError("没有可用于重连的 SSH 配置")
        config = dict(self._connection_config)
        for attempt in range(self._reconnect_attempts):
            try:
                self.disconnect()
                self.connect(config)
                return
            except Exception as e:
                if attempt == self._reconnect_attempts - 1:
                    raise RuntimeError(f"SSH 重连失败: {e}")
                time.sleep((attempt + 1) * 2)


# ── 共享客户端（全进程复用同一连接） ─────────────────────────────────────

_shared_client: SshSkillClient | None = None


def get_shared_client() -> SshSkillClient:
    """使用 user_config.yaml 获取进程级共享 SSH 客户端。"""
    global _shared_client
    config = _load_server_config()
    if (
        _shared_client is not None
        and _shared_client.connected
        and _shared_client._connection_config == config
    ):
        return _shared_client
    if _shared_client is not None:
        _shared_client.disconnect()
    client = SshSkillClient()
    client.connect(config)
    _shared_client = client
    return client


def close_shared_clients():
    """关闭进程级共享连接。"""
    global _shared_client
    if _shared_client is not None:
        try:
            _shared_client.disconnect()
        except Exception:
            pass
    _shared_client = None
