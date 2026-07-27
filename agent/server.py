"""WPAgent V4 FastAPI server entrypoint."""

from __future__ import annotations

import sys
from pathlib import Path
import atexit

import uvicorn


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.api.app import create_app
from agent.api.dependencies import ROOT as API_ROOT, get_agent, load_config


app = create_app()


# 启动服务器时预建共享 SSH 连接，和 main.py 的 CLI 入口保持一致。
def _init_shared_ssh(config: dict) -> None:
    from app.services.ssh_skill_client import close_shared_clients, get_shared_client

    atexit.register(close_shared_clients)
    ssh_alias = config.get("server", {}).get("ssh_alias", "")
    if not ssh_alias:
        return
    try:
        get_shared_client(ssh_alias)
    except Exception:
        # SshSkillClient 内部会打印包含远程身份的失败信息；这里不重复刷屏。
        pass


# 启动 FastAPI 服务器。
def start(port: int = 8000, host: str = "127.0.0.1"):
    config = load_config()
    log_dir = str(API_ROOT / config.get("local", {}).get("log_dir", "data/logs"))

    from agent.output import info, init_output

    init_output(log_dir)
    _init_shared_ssh(config)
    get_agent()

    info(f"WPAgent 服务器启动于 http://{host}:{port}")
    info(f"API 文档: http://{host}:{port}/docs")
    uvicorn.run(app, host=host, port=port, log_level="warning")


# 解析命令行参数并启动服务器。
def main():
    import argparse

    parser = argparse.ArgumentParser(description="WPAgent FastAPI 服务器")
    parser.add_argument("--port", type=int, default=8000, help="监听端口")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="监听地址")
    args = parser.parse_args()
    start(args.port, args.host)


if __name__ == "__main__":
    main()
