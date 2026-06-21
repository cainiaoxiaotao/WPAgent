from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {
        "env_prefix": "WPAGENT_",
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    project_root: Path = Path(__file__).resolve().parents[2]
    data_dir: Path | None = None
    runtime_dir: Path | None = None
    temp_dir: Path | None = None
    external_data_dir: Path | None = None
    radar_data_dir: Path | None = None
    source_code_dir: Path | None = None
    remote_config_path: str = "config/remote_servers.local.json"

    @property
    def resolved_data_dir(self) -> Path:
        if self.data_dir is None:
            return self.project_root / "data"
        p = Path(self.data_dir)
        return p if p.is_absolute() else self.project_root / p

    @property
    def resolved_runtime_dir(self) -> Path:
        if self.runtime_dir is None:
            return self.project_root / "runtime"
        p = Path(self.runtime_dir)
        return p if p.is_absolute() else self.project_root / p

    @property
    def resolved_temp_dir(self) -> Path:
        if self.temp_dir is None:
            return self.resolved_runtime_dir / "tmp"
        p = Path(self.temp_dir)
        return p if p.is_absolute() else self.project_root / p

    @property
    def resolved_remote_config_path(self) -> Path | None:
        if self.remote_config_path is None:
            return None
        p = Path(self.remote_config_path)
        return p if p.is_absolute() else self.project_root / p

    def resolve_path(self, relative: str) -> Path:
        return self.project_root / relative


settings = Settings()
