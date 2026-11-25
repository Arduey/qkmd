"""启动入口：python run.py 或 uvicorn app.main:app。

只依赖环境变量里的 PORT/HOST，方便在任何面板里指定端口。

另外导出一个 `app`，这样即使面板把入口文件填成 `run.py`（拼成 `run:app`），
gunicorn/uvicorn 也能正常加载，而不是报 attribute 找不到。
"""
from __future__ import annotations

import os

import uvicorn

from app.main import app

__all__ = ["app", "main"]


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
