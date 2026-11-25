"""站点设置的读取与校验。

`public.py` 和 `admin.py` 都要取宽度、倍数、文末内容，集中在这里避免两处
各写一份、改一处漏一处（模糊问题就是因为宽度/倍数需要成对使用）。
"""
from __future__ import annotations

from . import config
from .render import MAX_SCALE, MAX_WIDTH, MIN_SCALE, MIN_WIDTH


def site() -> dict:
    return config.load().get("site", {})


def width() -> int:
    """显示宽度（后台填的值）。"""
    raw = site().get("image_width")
    try:
        return max(MIN_WIDTH, min(MAX_WIDTH, int(raw if raw not in (None, "") else 900)))
    except (TypeError, ValueError):
        return 900


def scale() -> int:
    """高清倍数。缺失或非法时用 2（清晰度与体积的平衡点）。"""
    raw = site().get("image_scale")
    try:
        return max(MIN_SCALE, min(MAX_SCALE, int(raw if raw not in (None, "") else 2)))
    except (TypeError, ValueError):
        return 2


def footer() -> str:
    return str(site().get("footer") or "")


def default_theme() -> str:
    """全局默认主题 id。未知值回退 default，不用手动修正配置。"""
    raw = str(site().get("theme") or "").strip()
    if not raw:
        return "default"
    from . import themes

    return themes.resolve(raw)


# 这些路径被系统占用，不能作为文档名（动作 id）
RESERVED_NAMES: frozenset[str] = frozenset(
    {"admin", "login", "logout", "install", "static", "healthz", "favicon.ico", "robots.txt", "api"}
)
