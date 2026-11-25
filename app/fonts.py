"""字体管理：中英文与等宽字体的自动回退。

Noto Sans SC 覆盖中文与拉丁字母，DejaVu Sans Mono 覆盖代码里的符号，
但两者都有缺口，所以按字符查 cmap 选第一个能显示的字体。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont
from fontTools.ttLib import TTFont

from . import config


@dataclass(frozen=True)
class Face:
    path: Path
    bold: bool
    mono: bool
    _key: str

    @property
    def key(self) -> str:
        return self._key


EMOJI_FACE = "emoji"
# Inter：Linear 等产品的界面字体，只覆盖拉丁字符，中文仍回退到 Noto Sans SC
INTER_FACE = "inter"
INTER_BOLD_FACE = "inter-bold"


def _candidate_files() -> list[tuple[Path, bool, bool, str]]:
    """(路径, 粗体, 等宽, 标识) —— 顺序即回退优先级。

    emoji 放在最后：只有当目标字体和兜底字体都没有该字形时才会用到它，
    所以普通中文/英文/符号依然走原来的字体，不会因为装了 emoji 字体而改变观感。
    """
    d = config.FONT_DIR
    return [
        (d / "NotoSansSC-Regular.otf", False, False, "sans-regular"),
        (d / "NotoSansSC-Bold.otf", True, False, "sans-bold"),
        (d / "DejaVuSansMono.ttf", False, True, "mono-regular"),
        (d / "DejaVuSansMono-Bold.ttf", True, True, "mono-bold"),
        # 单色矢量 emoji（Noto Emoji）。CBDT 彩色位图版本 Pillow 加载不了，
        # 所以用这种 glyf 轮廓版本，任何 FreeType 都能渲染。
        # Inter 放在中文字体之后：拉丁字符会被优先用于西文观感，
        # 但它没有中文字形，所以中文自然回退到 Noto Sans SC。
        (d / "Inter-Regular.ttf", False, False, INTER_FACE),
        (d / "Inter-SemiBold.ttf", True, False, INTER_BOLD_FACE),
        # 单色矢量 emoji（Noto Emoji）。CBDT 彩色位图版本 Pillow 加载不了，
        # 所以用这种 glyf 轮廓版本，任何 FreeType 都能渲染。
        (d / "NotoEmoji-Regular.ttf", False, False, EMOJI_FACE),
    ]


@lru_cache(maxsize=1)
def _coverage() -> dict[str, set[int]]:
    """每个字体文件支持的码位集合。缺文件时为空集合。"""
    out: dict[str, set[int]] = {}
    for path, _bold, _mono, key in _candidate_files():
        codes: set[int] = set()
        if path.exists():
            try:
                tt = TTFont(str(path), lazy=True, fontNumber=0)
                for table in tt["cmap"].tables:
                    codes.update(table.cmap.keys())
                tt.close()
            except Exception:
                codes = set()
        out[key] = codes
    return out


_local = threading.local()


def _font_cache() -> dict[tuple[str, int], ImageFont.FreeTypeFont]:
    cache = getattr(_local, "fonts", None)
    if cache is None:
        cache = {}
        _local.fonts = cache
    return cache


def _font(path_str: str, size: int) -> ImageFont.FreeTypeFont:
    """每个线程独立持有一份字体对象。

    Pillow 的 FreeTypeFont 内部包着一个 FT_Face，getlength()/draw() 都不是
    线程安全的。同步路由会跑在 Starlette 的线程池里，多个请求可能并发渲染，
    共享同一个字体对象会读到错乱的度量甚至崩溃，所以按线程缓存。
    """
    cache = _font_cache()
    key = (path_str, size)
    font = cache.get(key)
    if font is None:
        font = ImageFont.truetype(path_str, size)
        cache[key] = font
    return font


def clear_thread_fonts() -> None:
    """清掉当前线程的字体缓存（换字体文件后调用）。"""
    _font_cache().clear()


class FontBook:
    """按 (粗体, 等宽) 组合选字体，并处理字符级回退。"""

    def __init__(self) -> None:
        self._faces = {c[3]: Face(c[0], c[1], c[2], c[3]) for c in _candidate_files()}
        self._cov = _coverage()
        self._have = {k: bool(v) for k, v in self._cov.items()}
        if not any(self._have.values()):
            raise RuntimeError(
                "未找到字体文件。请确认 assets/fonts 下的 "
                "NotoSansSC-Regular.otf / NotoSansSC-Bold.otf / DejaVuSansMono.ttf 存在。"
            )

    def available(self, key: str) -> bool:
        return self._have.get(key, False)

    def _order(
        self, bold: bool, mono: bool, family: str = "sans"
    ) -> list[Face]:
        """回退顺序：目标字体优先，其余字族兜底。

        family="inter" 时，拉丁字符优先用 Inter（Linear 风格），
        但它没有中文字形，中文会自然落到 Noto Sans SC。
        """
        if mono:
            first = ["mono-bold" if bold else "mono-regular", "mono-regular"]
            second = ["sans-bold" if bold else "sans-regular", "sans-regular", "sans-bold"]
        elif family == "inter":
            # 西文优先 Inter，中文回退 Noto Sans SC
            first = [
                INTER_BOLD_FACE if bold else INTER_FACE,
                INTER_FACE,
                "sans-bold" if bold else "sans-regular",
                "sans-regular",
            ]
            second = ["sans-bold", "mono-regular"]
        else:
            first = ["sans-bold" if bold else "sans-regular", "sans-regular", "sans-bold"]
            second = ["mono-regular"]
        out: list[Face] = []
        for key in first + second + [EMOJI_FACE]:
            face = self._faces.get(key)
            if face and self._have.get(key) and face not in out:
                out.append(face)
        return out

    def pick(self, ch: str, bold: bool, mono: bool, family: str = "sans") -> Face:
        cp = ord(ch)
        order = self._order(bold, mono, family)
        for face in order:
            if cp in self._cov.get(face.key, ()):  # type: ignore[arg-type]
                return face
        return order[0]

    def segments(
        self, text: str, bold: bool, mono: bool, family: str = "sans"
    ) -> list[tuple[Face, str]]:
        """把文本切成连续同字体的片段。"""
        out: list[tuple[Face, str]] = []
        buf: list[str] = []
        cur: Face | None = None
        for ch in text:
            face = self.pick(ch, bold, mono, family)
            if cur is None or face == cur:
                buf.append(ch)
                cur = face
            else:
                out.append((cur, "".join(buf)))
                buf = [ch]
                cur = face
        if buf and cur is not None:
            out.append((cur, "".join(buf)))
        return out

    def get(self, face: Face, size: int) -> ImageFont.FreeTypeFont:
        return _font(str(face.path), size)

    def measure(
        self, text: str, size: int, bold: bool, mono: bool, family: str = "sans"
    ) -> float:
        total = 0.0
        for face, chunk in self.segments(text, bold, mono, family):
            total += self.get(face, size).getlength(chunk)
        return total

    def line_height(self, size: int, bold: bool = False, mono: bool = False) -> int:
        face = self.pick("A", bold, mono)
        f = self.get(face, size)
        ascent, descent = f.getmetrics()
        return ascent + descent


@lru_cache(maxsize=1)
def book() -> FontBook:
    return FontBook()


def reset() -> None:
    book.cache_clear()
    _coverage.cache_clear()
    _font.cache_clear()
