"""环境自检：把部署时踩过的坑固化成回归测试。

核心场景来自线上真实故障：
服务器用 Python 3.15.2，配的是旧版 SQLAlchemy，import 阶段抛
`AssertionError: Class SQLCoreOperations directly inherits TypingOnly but has
additional attributes {'__static_attributes__', '__firstlineno__'}`
——因为 3.13 起解释器自动给每个类加 __static_attributes__，3.14 起加 __firstlineno__，
而旧版 SQLAlchemy 的 TypingOnly 检查没排除这两个名字。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import preflight  # noqa: E402


def test_min_python_enforced(monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 9, 0, "final", 0))
    with pytest.raises(RuntimeError) as exc:
        preflight.check_python()
    assert "版本过低" in str(exc.value)
    assert "3.10" in str(exc.value)


def test_current_python_passes(monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 12, 8, "final", 0))
    assert preflight.check_python() == []


def test_too_new_python_returns_warning_not_error(monkeypatch):
    """比实测上限还新时只提示，不阻止启动。"""
    monkeypatch.setattr(sys, "version_info", (3, 15, 2, "final", 0))
    warnings = preflight.check_python()
    assert len(warnings) == 1
    assert "3.15" in warnings[0]


def test_missing_dependency_is_named(monkeypatch):
    """缺依赖要明确说出包名，而不是丢一个 ModuleNotFoundError。"""
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "pymysql":
            raise ImportError("no module")
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    with pytest.raises(RuntimeError) as exc:
        preflight.check_deps()
    assert "PyMySQL" in str(exc.value)
    assert "requirements.txt" in str(exc.value)


def test_old_sqlalchemy_on_new_python_is_caught(monkeypatch):
    """Python 3.13+ 且 SQLAlchemy<2.1 时要显式提示升级。"""
    monkeypatch.setattr(sys, "version_info", (3, 15, 2, "final", 0))

    fake = type(sys)("sqlalchemy")
    fake.__version__ = "2.0.36"

    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "sqlalchemy":
            return fake
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    warnings = preflight.check_sqlalchemy_new_python()
    assert warnings
    assert "2.1" in warnings[0]


def test_sqlalchemy_assertion_becomes_readable_error(monkeypatch):
    """旧版 SQLAlchemy 在 3.13+ 上的 AssertionError 要转成人能看懂的提示。"""
    monkeypatch.setattr(sys, "version_info", (3, 15, 2, "final", 0))

    def boom(name, *a, **kw):
        if name == "sqlalchemy":
            raise AssertionError(
                "Class SQLCoreOperations directly inherits TypingOnly "
                "but has additional attributes {'__static_attributes__'}"
            )
        return __import__(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", boom)
    with pytest.raises(RuntimeError) as exc:
        preflight.check_sqlalchemy_new_python()
    msg = str(exc.value)
    assert "不兼容" in msg
    assert "SQLAlchemy>=2.1" in msg


def test_old_python_skips_sqlalchemy_check(monkeypatch):
    """3.13 以下不会踩这个坑，不应产生噪音。"""
    monkeypatch.setattr(sys, "version_info", (3, 12, 8, "final", 0))
    assert preflight.check_sqlalchemy_new_python() == []


def test_new_enough_sqlalchemy_no_warning(monkeypatch):
    monkeypatch.setattr(sys, "version_info", (3, 15, 2, "final", 0))

    fake = type(sys)("sqlalchemy")
    fake.__version__ = "2.1.9"

    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "sqlalchemy":
            return fake
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    assert preflight.check_sqlalchemy_new_python() == []


def test_run_all_returns_list():
    result = preflight.run_all()
    assert isinstance(result, list)

def test_fonttools_missing_is_reported(monkeypatch):
    """线上真实漏装过 fontTools，缺了必须明确点名，而不是丢 traceback。"""
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "fontTools":
            raise ImportError("no module")
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    with pytest.raises(RuntimeError) as exc:
        preflight.check_deps()
    assert "fonttools" in str(exc.value).lower()


def test_starlette_missing_is_reported(monkeypatch):
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "starlette":
            raise ImportError("no module")
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    with pytest.raises(RuntimeError) as exc:
        preflight.check_deps()
    assert "starlette" in str(exc.value).lower()
