from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.ssh_skill_client import close_shared_clients, get_shared_client


def main() -> None:
    parser = argparse.ArgumentParser(description="Credential-safe neutral SSH helper")
    subparsers = parser.add_subparsers(dest="action", required=True)

    execute = subparsers.add_parser("exec")
    execute.add_argument("--cwd", default="")
    execute.add_argument("--timeout", type=int, default=300)
    execute.add_argument("command")

    download = subparsers.add_parser("download")
    download.add_argument("remote_path")
    download.add_argument("local_path")

    upload = subparsers.add_parser("upload")
    upload.add_argument("local_path")
    upload.add_argument("remote_path")

    args = parser.parse_args()
    client = get_shared_client()
    try:
        if args.action == "exec":
            code, stdout, stderr = client.execute(
                args.command,
                cwd=args.cwd,
                timeout=args.timeout,
            )
            print(json.dumps({
                "exit_code": code,
                "stdout": stdout,
                "stderr": stderr,
            }, ensure_ascii=False))
            raise SystemExit(0 if code == 0 else 1)
        if args.action == "download":
            local_path = Path(args.local_path).resolve()
            local_path.parent.mkdir(parents=True, exist_ok=True)
            result = client.download_file(args.remote_path, local_path)
            print(json.dumps({"status": "completed", "result": result}, default=str))
            return
        if args.action == "upload":
            result = client.upload_file(Path(args.local_path), args.remote_path)
            print(json.dumps({"status": "completed", "result": result}, default=str))
            return
    finally:
        close_shared_clients()


if __name__ == "__main__":
    main()
