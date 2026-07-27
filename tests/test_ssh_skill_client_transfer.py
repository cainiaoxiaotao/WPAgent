from __future__ import annotations

from pathlib import Path

from app.services.ssh_skill_client import SshSkillClient, _load_ssh_config


class FakeStat:
    def __init__(self, size: int) -> None:
        self.st_size = size


def test_ssh_config_supports_utf8_chinese_comments(tmp_path):
    """Windows 下的 UTF-8 中文注释不应导致 SSH 别名解析失败。"""
    config_path = tmp_path / "config"
    config_path.write_text(
        "# 成都服务器配置\n"
        "Host wrf-server\n"
        "  HostName example.host\n"
        "  User user\n",
        encoding="utf-8",
    )

    config = _load_ssh_config(config_path)
    resolved = config.lookup("wrf-server")

    assert resolved["hostname"] == "example.host"
    assert resolved["user"] == "user"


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
