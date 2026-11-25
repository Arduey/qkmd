"""入口可加载性：面板会把「入口文件」+「应用名称」拼成 模块:变量。

宝塔「Python 项目管理」的 gunicorn 启动方式不支持自定义 worker class，
它会按填的字段拼出加载目标。不同人填法不同，这里保证常见填法都能加载，
避免部署时出现 "Failed to find attribute 'app' in module"。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TARGETS = [
    "app.main:app",       # 入口文件填 app/main.py，应用名称填 app
    "main:app",           # 入口文件填 main.py，应用名称填 app
    "main:application",   # 应用名称误填成 application
    "run:app",            # 入口文件填 run.py
]


@pytest.mark.parametrize("target", TARGETS)
def test_entrypoint_loads_as_asgi_app(target: str):
    from uvicorn.importer import import_from_string

    obj = import_from_string(target)
    # ASGI 应用是可调用的；FastAPI 实例同时带 router
    assert callable(obj)
    assert hasattr(obj, "router")


def test_toplevel_main_exposes_app():
    import main as top

    assert top.app is not None
    assert callable(top.app)


def test_app_package_exports_same_object():
    """三处入口必须指向同一个 app 实例，不能各建一个。"""
    import run
    from app.main import app as real
    import main as top

    assert top.app is real
    assert run.app is real


def test_static_dir_exists():
    """StaticFiles 在 import 时就要求目录存在，缺了会直接启动失败。"""
    assert (ROOT / "app" / "static").is_dir()
    assert (ROOT / "app" / "templates").is_dir()


def test_fonts_present():
    """字体缺失会在首次渲染时报错，这里提前暴露。"""
    fonts = ROOT / "assets" / "fonts"
    for name in [
        "NotoSansSC-Regular.otf",
        "NotoSansSC-Bold.otf",
        "DejaVuSansMono.ttf",
        "DejaVuSansMono-Bold.ttf",
    ]:
        assert (fonts / name).is_file(), f"缺少字体 {name}"
