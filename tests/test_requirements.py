"""依赖清单完整性：代码里 import 的第三方包，必须在 requirements.txt 里。

这条测试来自一次真实故障：`app/fonts.py` 用了 fontTools，但 requirements.txt 漏写，
本地因为手动 pip install 过所以测不出来，上传到服务器后所有 worker 启动即崩：
    ModuleNotFoundError: No module named 'fontTools'

靠人眼核对容易漏，所以用 AST 扫真实 import 与清单比对。
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# import 名 -> PyPI 包名（两者不同名时需要映射）
PACKAGE_NAMES = {
    "PIL": "Pillow",
    "sqlalchemy": "SQLAlchemy",
    "pymysql": "PyMySQL",
    "fontTools": "fonttools",
    "markdown_it": "markdown-it-py",
    "multipart": "python-multipart",
    "jinja2": "Jinja2",
    "yaml": "PyYAML",
    "dotenv": "python-dotenv",
}

# 项目自身的模块，不算第三方
LOCAL = {"app", "main", "run", "tests"}


def _module_sources() -> list[Path]:
    files = list(ROOT.glob("app/**/*.py"))
    for extra in ("main.py", "run.py"):
        p = ROOT / extra
        if p.is_file():
            files.append(p)
    return files


def _third_party_imports() -> dict[str, set[str]]:
    """返回 {import 名: {出现位置}}。"""
    stdlib = set(sys.stdlib_module_names)
    found: dict[str, set[str]] = {}
    for path in _module_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                # level>0 是相对导入（项目内部），跳过
                if node.level == 0 and node.module:
                    names = [node.module.split(".")[0]]
            for name in names:
                if name in stdlib or name in LOCAL:
                    continue
                found.setdefault(name, set()).add(str(path.relative_to(ROOT)))
    return found


def _declared() -> set[str]:
    """requirements.txt 里声明的包名（小写）。"""
    out: set[str] = set()
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        name = re.split(r"[<>=!~\[;]", line)[0].strip().lower()
        if name:
            out.add(name)
    return out


def test_every_import_is_declared():
    """核心断言：任何第三方 import 都要能在清单里找到。"""
    declared = _declared()
    missing = []
    for module, places in sorted(_third_party_imports().items()):
        pkg = PACKAGE_NAMES.get(module, module).lower()
        if pkg not in declared:
            missing.append(f"{module} (需要写 {PACKAGE_NAMES.get(module, module)}) ← {sorted(places)}")
    assert missing == [], "requirements.txt 漏了这些依赖（服务器上会启动即崩）：\n" + "\n".join(missing)


def test_fonttools_declared():
    """单独钉住这次线上故障的包，防止被误删。"""
    assert "fonttools" in _declared()


def test_sqlalchemy_floor_is_2_1():
    """Python 3.13+ 上 SQLAlchemy 必须 >=2.1，否则 import 阶段断言失败。"""
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    m = re.search(r"^SQLAlchemy\s*>=\s*([\d.]+)", text, re.MULTILINE | re.IGNORECASE)
    assert m, "requirements.txt 里应显式写 SQLAlchemy>=2.1"
    major, minor = (int(x) for x in m.group(1).split(".")[:2])
    assert (major, minor) >= (2, 1), f"SQLAlchemy 下限过低：{m.group(1)}"


@pytest.mark.parametrize("pkg", ["fastapi", "uvicorn", "PyMySQL", "Pillow", "fonttools"])
def test_core_packages_present(pkg: str):
    assert pkg.lower() in _declared()


def test_no_duplicate_declarations():
    """重复声明容易导致版本约束互相矛盾。"""
    names = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        names.append(re.split(r"[<>=!~\[;]", line)[0].strip().lower())
    dupes = {n for n in names if names.count(n) > 1}
    assert dupes == set(), f"重复声明：{dupes}"