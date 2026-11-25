"""启动期环境自检。

存在的理由：部署时最常见的两类失败都不是业务 bug，而是环境问题，
且原始报错很难看懂：

1. Python 版本太新，某个依赖的旧版本还没适配，报一堆 typing/断言错误；
2. 依赖没装全（面板里「安装依赖包」没跑、或选了空的虚拟环境）。

这里在导入第三方库之前先检查一遍，给出能直接照着做的中文提示。
"""
from __future__ import annotations

import sys

MIN_PY = (3, 10)
# 建议上限：超过这个版本，部分依赖可能还没跟上（见下方 SQLAlchemy 说明）
TESTED_PY_MAX = (3, 13)


def _fmt(v: tuple[int, ...]) -> str:
    return ".".join(str(x) for x in v)


def check_python() -> list[str]:
    """返回警告列表；不满足最低要求时抛 RuntimeError。"""
    cur = sys.version_info[:2]
    if cur < MIN_PY:
        raise RuntimeError(
            f"Python 版本过低：当前 {_fmt(cur)}，需要 >= {_fmt(MIN_PY)}。"
            "请在面板「Python环境」里选一个 3.10 以上的版本。"
        )
    if cur > TESTED_PY_MAX:
        return [
            f"Python {_fmt(cur)} 较新（本项目实测到 {_fmt(TESTED_PY_MAX)}）。"
            "若启动报 typing/TypingOnly 之类的断言错误，通常是某个依赖的旧版本"
            "还没适配新版解释器，请先确认 requirements.txt 里的依赖已全部升级到最新。"
        ]
    return []


def check_deps() -> list[str]:
    """检查关键依赖能否导入，缺哪个就明确说是哪个。"""
    missing: list[str] = []
    for mod, pip_name in [
        ("fastapi", "fastapi"),
        ("uvicorn", "uvicorn[standard]"),
        ("starlette", "starlette"),
        ("sqlalchemy", "SQLAlchemy"),
        ("pymysql", "PyMySQL"),
        ("PIL", "Pillow"),
        # fontTools 是线上真实漏装过的包（渲染模块的字符回退要用），
        # 缺了会在 import app.render 时直接 ModuleNotFoundError。
        ("fontTools", "fonttools"),
        ("jinja2", "Jinja2"),
        ("markdown_it", "markdown-it-py"),
        ("httpx", "httpx"),
        ("itsdangerous", "itsdangerous"),
        ("multipart", "python-multipart"),
    ]:
        try:
            __import__(mod)
        except Exception:
            missing.append(pip_name)
    if missing:
        raise RuntimeError(
            "缺少依赖：" + "、".join(missing) + "。"
            "请在面板「安装依赖包」里填 requirements.txt 并重新安装，"
            "或手动执行 pip install -r requirements.txt。"
        )
    return []


def check_sqlalchemy_new_python() -> list[str]:
    """针对 Python 3.13+ 单独点名 SQLAlchemy 版本问题。

    新版解释器会给每个类自动加 __static_attributes__（3.13）/ __firstlineno__（3.14），
    SQLAlchemy 2.0.x 的 TypingOnly 检查没排除它们，import 时就断言失败。
    """
    if sys.version_info[:2] < (3, 13):
        return []
    try:
        import sqlalchemy
    except AssertionError as exc:  # 正是上面描述的那种失败
        raise RuntimeError(
            "SQLAlchemy 与你当前的 Python 版本不兼容（"
            f"Python {_fmt(sys.version_info[:2])}）。现象是导入时抛 AssertionError："
            f"{exc}\n"
            "解决：升级 SQLAlchemy 到 2.1 或更高 —— pip install -U 'SQLAlchemy>=2.1'"
        ) from exc
    except Exception:
        return []  # 其它导入错误交给 check_deps 报

    ver = getattr(sqlalchemy, "__version__", "0")
    try:
        major, minor = (int(x) for x in ver.split(".")[:2])
    except ValueError:
        return []
    if (major, minor) < (2, 1):
        return [
            f"SQLAlchemy 版本偏低（{ver}），在 Python {_fmt(sys.version_info[:2])} 上可能"
            "导入失败。建议升级：pip install -U 'SQLAlchemy>=2.1'。"
        ]
    return []


def run_all() -> list[str]:
    warnings = check_python()
    warnings += check_deps()
    warnings += check_sqlalchemy_new_python()
    return warnings