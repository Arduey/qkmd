"""顶层 ASGI 入口，供 gunicorn / uvicorn 以 `main:app` 加载。

存在的理由：宝塔「Python 项目管理」的 gunicorn 启动方式会把
「入口文件」+「应用名称」拼成 `模块:变量`。不同人填法不一样：

* 入口文件 `main.py`     → 模块 `main`     → `main:app`      ← 本文件负责
* 入口文件 `app/main.py` → 模块 `app.main` → `app.main:app`  ← app/main.py 负责

两个都能用，填哪个都不会报 "Failed to find attribute 'app'"。

注意：这里只是导出对象，真正的装配在 app/main.py。
"""
from __future__ import annotations

from app.main import app

# 面板里「应用名称」常被填成 app / application / main，一并兼容，
# 避免因为一个字段填错就报 attribute 找不到。
application = app
main = app

__all__ = ["app", "application", "main"]
