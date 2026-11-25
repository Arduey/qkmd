"""启动入口：python run.py 或 uvicorn app.main:app。

只依赖环境变量里的 PORT/HOST，方便在任何面板里指定端口。
"""
from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.environ.get("QKMD_HOST") or os.environ.get("HOST") or "0.0.0.0"
    port = int(os.environ.get("QKMD_PORT") or os.environ.get("PORT") or 8000)
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level=os.environ.get("QKMD_LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
