"""Remote server configuration models and service.

Loads from config/remote_servers.local.json (private, git-ignored).
Falls back to config/remote_servers.example.json with clear error if local is missing.
Never logs passwords.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


# ── Pydantic models matching remote_servers.*.json structure ──────────

class RemoteConnectionConfig(BaseModel):
    host: str
    port: int = 22
    username: str
    auth_type: Literal["password", "key"] = "password"
    password: str = ""
    identity_file: str = ""
    initial_cwd: str = "~"
    auto_reconnect: bool = False


class RemotePaths(BaseModel):
    home_dir: str = ""
    project_dir: str = ""
    wps_dir: str = ""
    wrf_dir: str = ""
    wrf_run_dir: str = ""
    palm_dir: str = ""
    palm_jobs_dir: str = ""
    palm_script_dir: str = ""
    palmrun_path: str = ""
    palmpy_dir: str = ""
    wrf4palm_dir: str = ""
    wps_geog_dir: str = ""
    era5_dir: str = ""


class RemoteCommands(BaseModel):
    check_system: str = ""
    list_wps_outputs: str = ""
    list_wrfout: str = ""
    list_palm_jobs: str = ""
    list_palm_output: str = ""
    tail_palm_log: str = ""
    run_wps: str = ""
    run_wrf: str = ""
    run_palm: str = ""


class RemoteDefaults(BaseModel):
    mpi_ranks: int = 8
    tasks_per_node: int = 8
    shell: str = "bash"
    case_name_policy: str = ""
    default_job_name: str = ""


class RemoteServerDef(BaseModel):
    label: str = ""
    connection: RemoteConnectionConfig = Field(default_factory=RemoteConnectionConfig)
    paths: RemotePaths = Field(default_factory=RemotePaths)
    commands: RemoteCommands = Field(default_factory=RemoteCommands)
    defaults: RemoteDefaults = Field(default_factory=RemoteDefaults)


class RemoteServersConfig(BaseModel):
    active_server: str = ""
    servers: dict[str, RemoteServerDef] = Field(default_factory=dict)


# ── RemoteConfigService ──────────────────────────────────────────────

_VAR_PATTERN = re.compile(r"\{(\w+)\}")


class RemoteConfigService:
    """Loads and provides access to remote server configuration."""

    def __init__(self, config_path: str | Path) -> None:
        self._config_path = Path(config_path)
        self._config: RemoteServersConfig = self._load()
        self._active: RemoteServerDef | None = None

    @property
    def config(self) -> RemoteServersConfig:
        return self._config

    @property
    def active_server_name(self) -> str:
        return self._config.active_server

    def get_active_server(self) -> RemoteServerDef:
        if self._active is not None:
            return self._active
        name = self._config.active_server
        if name not in self._config.servers:
            raise KeyError(f"Active server '{name}' not found in config")
        self._active = self._config.servers[name]
        return self._active

    def get_server(self, name: str) -> RemoteServerDef:
        if name not in self._config.servers:
            raise KeyError(f"Server '{name}' not found in config")
        return self._config.servers[name]

    def render_command(
        self,
        template_name: str,
        server: RemoteServerDef | None = None,
        **extra: Any,
    ) -> str:
        """Render a command template, replacing {var} placeholders with actual values.

        Placeholders are sourced from server.paths, server.defaults, and extra kwargs.
        """
        srv = server or self.get_active_server()
        commands = srv.commands
        template: str = getattr(commands, template_name, "")
        if not template:
            raise KeyError(f"Command template '{template_name}' not found")

        vars_pool: dict[str, Any] = {}
        vars_pool.update(srv.paths.model_dump())
        vars_pool.update(srv.defaults.model_dump())
        vars_pool.update(extra)

        def _replacer(m: re.Match) -> str:
            key = m.group(1)
            return str(vars_pool.get(key, m.group(0)))

        return _VAR_PATTERN.sub(_replacer, template)

    @staticmethod
    def mask_password(text: str) -> str:
        """Replace any password value with '***' for safe logging."""
        return re.sub(r'"password"\s*:\s*"[^"]*"', '"password":"***"', text)

    def safe_status(self) -> dict[str, Any]:
        """Return status dict with password masked."""
        raw = self._config.model_dump()
        raw_str = json.dumps(raw, ensure_ascii=False)
        masked = self.mask_password(raw_str)
        return json.loads(masked)

    def _load(self) -> RemoteServersConfig:
        local_path = self._config_path

        if local_path.exists():
            raw = json.loads(local_path.read_text(encoding="utf-8"))
            # Mask password before any potential logging
            if "servers" in raw:
                for srv in raw["servers"].values():
                    conn = srv.get("connection", {})
                    if "password" in conn:
                        conn["password"] = conn["password"]  # keep for use, don't log
            return RemoteServersConfig(**raw)

        # Local file missing — try example for structure reference
        example_path = local_path.with_name(
            local_path.name.replace(".local.json", ".example.json")
        )
        if example_path.exists():
            raise FileNotFoundError(
                f"Remote config not found at {local_path}. "
                f"Copy {example_path.name} to {local_path.name} and fill in real values."
            )
        raise FileNotFoundError(
            f"Remote config not found at {local_path}. "
            f"No example template found either."
        )


# ── Global singleton ─────────────────────────────────────────────────

_service: RemoteConfigService | None = None


def get_remote_config_service() -> RemoteConfigService | None:
    return _service


def init_remote_config_service(config_path: str | Path) -> RemoteConfigService:
    global _service
    _service = RemoteConfigService(config_path)
    return _service
