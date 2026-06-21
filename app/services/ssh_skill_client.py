"""SshSkillClient — Paramiko 长连接封装，替代 ssh-skill 子进程方案。

取代 V2 的 RemoteExecutionService。直接使用 Paramiko 管理 SSH 连接，
所有 execute()、upload_file()、download_file() 复用同一连接，不产生子进程。

用法：
    exe = SshSkillClient()
    exe.connect_with_alias("wrf-server")
    exe.execute("echo hello")
    exe.upload_file(Path("local.txt"), "/remote/path.txt")
    exe.download_file("/remote/file", Path("local"))
    exe.disconnect()
"""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path
from typing import Any

import paramiko


class SshSkillClient:
    """Paramiko 长连接 SSH 客户端。

    替代 ssh-skill 子进程方案。内部维护单一 Paramiko SSHClient 连接，
    所有 execute() 复用同一连接。连接断开自动重连。
    """

    def __init__(self) -> None:
        self._host = ""
        self._port = 22
        self._username = ""
        self._alias = ""
        self._home_dir = ""
        self._cwd = "."
        self._connected = False
        self._client: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._env = ""  # prepended to every command
        self._reconnect_attempts = 2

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

    # ── 连接管理 ──────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "host": self._host,
            "port": self._port,
            "username": self._username,
            "home_dir": self._home_dir,
            "cwd": self._cwd,
            "alias": self._alias,
        }

    def connect(self, config: Any) -> dict[str, Any]:
        """通过配置对象连接。兼容 RemoteConnectionConfig / dict。"""
        self.disconnect()

        def _g(obj, key, default=None):
            return (
                getattr(obj, key, None)
                or (obj.get(key) if hasattr(obj, "get") else None)
                or default
            )

        host = _g(config, "host", "")
        port = int(_g(config, "port", 22))
        username = _g(config, "username", "")

        self._host = host
        self._port = port
        self._username = username
        self._alias = host

        self._connect_paramiko(hostname=host, port=port, username=username)
        self._detect_home()
        self._connected = True
        self._cwd = self._home_dir
        return self.status()

    def connect_with_alias(self, alias: str) -> dict[str, Any]:
        """通过 SSH 别名连接（如 'wrf-server'）。

        从 ~/.ssh/config 读取主机、端口、用户、密钥，建立 Paramiko 长连接。
        """
        self.disconnect()
        self._alias = alias

        # 读取 SSH config
        ssh_config_path = Path.home() / ".ssh" / "config"
        if not ssh_config_path.exists():
            raise RuntimeError(f"SSH 配置文件不存在: {ssh_config_path}")

        try:
            ssh_config = paramiko.SSHConfig.from_path(str(ssh_config_path))
            cfg = ssh_config.lookup(alias)
        except Exception as e:
            raise RuntimeError(f"无法读取 SSH 配置 '{alias}': {e}")

        hostname = cfg.get("hostname", alias)
        port = int(cfg.get("port", 22))
        username = cfg.get("user", "")
        key_file = cfg.get("identityfile", [None])[0]

        self._host = hostname
        self._port = port
        self._username = username

        # 连接参数
        connect_kwargs: dict[str, Any] = {
            "hostname": hostname,
            "port": port,
            "username": username,
            "timeout": 30,
            "compress": True,
        }

        if key_file:
            key_path = os.path.expanduser(key_file)
            if os.path.exists(key_path):
                connect_kwargs["key_filename"] = key_path
            connect_kwargs["look_for_keys"] = True
            connect_kwargs["allow_agent"] = True
        else:
            connect_kwargs["look_for_keys"] = True
            connect_kwargs["allow_agent"] = True

        # 建立 Paramiko 连接
        self._client = paramiko.SSHClient()
        self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            self._client.connect(**connect_kwargs)
        except Exception as e:
            raise RuntimeError(f"SSH 连接失败 '{alias}': {e}")

        # SFTP 通道
        self._sftp = self._client.open_sftp()

        # 探测 home 目录
        self._detect_home()

        self._connected = True
        self._cwd = self._home_dir
        return self.status()

    def disconnect(self) -> None:
        """关闭 SSH 连接。"""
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

    def upload_file(self, local: Path, remote_path: str, progress_callback=None) -> bool:
        """上传本地文件到远程路径。

        Args:
            local: 本地文件路径
            remote_path: 远程目标路径
            progress_callback: 可选进度回调, 签名 callback(transferred, total)
        """
        self._ensure_connected()
        self._ensure_sftp()
        try:
            self._sftp.put(str(local), remote_path, callback=progress_callback)
            return True
        except Exception:
            return False

    def download_file(self, remote_path: str, local: Path, progress_callback=None) -> bool:
        """下载远程文件到本地路径。

        Args:
            remote_path: 远程文件路径
            local: 本地目标路径
            progress_callback: 可选进度回调, 签名 callback(transferred, total)
        """
        self._ensure_connected()
        self._ensure_sftp()
        local.parent.mkdir(parents=True, exist_ok=True)
        try:
            # SFTP 下载加 300s 超时，防止大文件卡死
            import socket
            _chan = self._sftp.get_channel()
            if _chan and _chan.sock:
                _chan.sock.settimeout(300)
            self._sftp.get(remote_path, str(local), callback=progress_callback)
            return True
        except Exception:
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
        self, hostname: str, port: int, username: str, password: str | None = None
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
        if password:
            kwargs["password"] = password
            kwargs["look_for_keys"] = False
            kwargs["allow_agent"] = False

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
        for attempt in range(self._reconnect_attempts):
            try:
                self.disconnect()
                if self._alias:
                    self.connect_with_alias(self._alias)
                else:
                    raise RuntimeError("无别名，无法重连")
                return
            except Exception as e:
                if attempt == self._reconnect_attempts - 1:
                    raise RuntimeError(f"SSH 重连失败: {e}")
                time.sleep((attempt + 1) * 2)


# ── 共享客户端（全进程复用同一连接） ─────────────────────────────────────

_client_cache: dict[str, SshSkillClient] = {}


def get_shared_client(alias: str = "wrf-server") -> SshSkillClient:
    """获取共享 SSH 客户端，同 alias 复用同一连接。

    首次调用时建立连接，之后返回缓存的客户端。
    连接断开时会自动重连。
    """
    if alias in _client_cache and _client_cache[alias].connected:
        return _client_cache[alias]
    client = SshSkillClient()
    client.connect_with_alias(alias)
    _client_cache[alias] = client
    return client


def close_shared_clients():
    """关闭所有共享连接。"""
    for alias, client in _client_cache.items():
        try:
            client.disconnect()
        except Exception:
            pass
    _client_cache.clear()
