from __future__ import annotations

from pathlib import Path

from app.services.ssh_skill_client import SshSkillClient, _load_server_config


class FakeStat:
    def __init__(self, size: int) -> None:
        self.st_size = size


def test_user_config_loads_password_authentication(tmp_path):
    """SSH 连接信息只从 user_config.yaml 的 server 配置块读取。"""
    config_path = tmp_path / "user_config.yaml"
    config_path.write_text(
        "server:\n"
        "  host: 10.0.0.1\n"
        "  port: 2222\n"
        "  username: user\n"
        "  auth_type: password\n"
        "  password: secret\n",
        encoding="utf-8",
    )

    config = _load_server_config(config_path)

    assert config == {
        "host": "10.0.0.1",
        "port": 2222,
        "username": "user",
        "auth_type": "password",
        "password": "secret",
        "identity_file": "",
    }


class FakeChannel:
    def __init__(self) -> None:
        self.timeout = None

    def settimeout(self, timeout: int) -> None:
        self.timeout = timeout


class FakeSftp:
    def __init__(self) -> None:
        self.channel = FakeChannel()
        self.downloaded: tuple[str, str] | None = None

    def get_channel(self) -> FakeChannel:
        return self.channel

    def stat(self, remote: str) -> FakeStat:
        return FakeStat(len("downloaded"))

    def get(self, remote: str, local: str, callback=None) -> None:
        self.downloaded = (remote, local)
        Path(local).write_text("downloaded", encoding="utf-8")


def test_download_file_uses_channel_settimeout_without_sock(tmp_path):
    """SFTP channel 没有 sock 属性时，也应正常下载。"""
    client = SshSkillClient()
    fake_sftp = FakeSftp()
    client._sftp = fake_sftp
    client._ensure_connected = lambda: None
    client._ensure_sftp = lambda: None

    local = tmp_path / "met_em.d04.2026-05-22_06_00_00.nc"

    ok = client.download_file(
        "/remote/wps/met_em.d04.2026-05-22_06:00:00.nc",
        local,
    )

    assert ok is True
    assert local.read_text(encoding="utf-8") == "downloaded"
    assert fake_sftp.channel.timeout == 300
    assert fake_sftp.downloaded == (
        "/remote/wps/met_em.d04.2026-05-22_06:00:00.nc",
        str(local.with_name(local.name + ".part")),
    )
    assert client.last_transfer_error == ""
