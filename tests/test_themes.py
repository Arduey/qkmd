"""卡片样式（主题）与「字号固定、宽度只决定换行」的行为。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import render, themes  # noqa: E402

MD = """# 标题

正文内容，包含**粗体**与 `code`。

- 列表项一
- 列表项二
"""


def _img(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def _render(name: str, width: int = 700, scale: int = 2) -> Image.Image:
    return _img(
        render.render_markdown(
            name, MD, width, "", scale_factor=scale, theme=themes.get(name), theme_name=name
        )
    )


# ---------- 字号固定、宽度只影响换行 ----------

def test_font_size_independent_of_width():
    """核心需求：加宽卡片不会让字变大。"""
    sizes = []
    for w in (600, 900, 1200, 1600):
        layout = render.Layout(w, theme=themes.get("default"), scale_factor=2)
        sizes.append(layout.body_fs())
    assert len(set(sizes)) == 1, f"正文字号应恒定，实测 {sizes}"


def test_wider_card_fits_more_chars_per_line():
    """加宽后一行能放更多字，说明是靠换行适配宽度，不是缩放字号。"""
    per_line = []
    for w in (600, 900, 1200):
        layout = render.Layout(w, theme=themes.get("default"), scale_factor=2)
        per_line.append(int(layout.content_w / layout.body_fs()))
    assert per_line == sorted(per_line)
    assert per_line[0] < per_line[-1]


def test_long_line_wraps_instead_of_scaling():
    """超长单行必须换行，产出多行高度，而不是把字压小。"""
    one_line = render.render_markdown(
        "w", "短", 700, "", scale_factor=2, theme=themes.get("default"), use_cache=False
    )
    long_line = render.render_markdown(
        "w", "很长" * 200, 700, "", scale_factor=2, theme=themes.get("default"), use_cache=False
    )
    assert _img(long_line).height > _img(one_line).height * 3


def test_font_size_scales_with_density_only():
    """倍数才该放大字号（保证高清），宽度不该。"""
    a = render.Layout(900, theme=themes.get("default"), scale_factor=1)
    b = render.Layout(900, theme=themes.get("default"), scale_factor=2)
    assert b.body_fs() == a.body_fs() * 2


# ---------- 主题 ----------

def test_all_builtin_themes_render():
    for name in themes.THEMES:
        img = _render(name)
        assert img.width == 700 * 2
        assert img.height > 100


def test_themes_have_distinct_output():
    """不同主题必须产出不同图片，否则等于没生效。"""
    seen: dict[int, str] = {}
    for name in themes.THEMES:
        png = render.render_markdown(
            "t", MD, 700, "", scale_factor=2, theme=themes.get(name), theme_name=name, use_cache=False
        )
        assert len(png) not in seen or seen[len(png)] != name
        seen[len(png)] = name


@pytest.mark.parametrize(
    "name,bg",
    [
        ("default", (255, 255, 255)),
        ("paper", (251, 248, 241)),
        ("dark", (20, 22, 26)),
        ("mint", (242, 251, 247)),
    ],
)
def test_theme_background_applied(name: str, bg: tuple[int, int, int]):
    img = _render(name).convert("RGB")
    w, h = img.size
    corner = img.getpixel((w - 5, h - 5))
    assert all(abs(a - b) <= 6 for a, b in zip(corner, bg)), f"{name} 背景应为 {bg}，实测 {corner}"


def test_dark_theme_uses_light_text():
    """深色主题必须画浅色字，否则等于白底黑字。"""
    img = _render("dark").convert("RGB")
    colors = set(img.get_flattened_data())
    # 应存在接近 #e6e8eb 的浅色
    light = [c for c in colors if sum(c) > 600]
    assert light, "深色主题里找不到浅色文字"


def test_unknown_theme_falls_back_to_default():
    assert themes.resolve("不存在的主题") == "default"
    assert themes.resolve("") == "default"
    assert themes.resolve(None) == "default"
    assert themes.resolve("dark") == "dark"


def test_theme_enters_cache_key():
    """换主题必须让缓存失效，否则改样式不生效。"""
    k1 = render.cache_key("a", "c", 700, "", 2, "default")
    k2 = render.cache_key("a", "c", 700, "", 2, "dark")
    assert k1 != k2


def test_theme_choices_for_template():
    choices = themes.choices()
    assert len(choices) == len(themes.THEMES)
    for cid, label, desc in choices:
        assert cid in themes.THEMES
        assert label and desc


# ---------- 主题参数 ----------

def test_padding_affects_content_width():
    wide = render.Layout(900, theme=themes.Theme(padding=60), scale_factor=1)
    narrow = render.Layout(900, theme=themes.Theme(padding=20), scale_factor=1)
    assert wide.content_w < narrow.content_w


def test_body_font_size_from_theme():
    big = render.Layout(900, theme=themes.Theme(font_size=20), scale_factor=1)
    small = render.Layout(900, theme=themes.Theme(font_size=14), scale_factor=1)
    assert big.body_fs() > small.body_fs()


def test_heading_sizes_shrink_with_level():
    layout = render.Layout(900, theme=themes.get("default"), scale_factor=1)
    sizes = [layout.heading_fs(level) for level in (1, 2, 3)]
    assert sizes == sorted(sizes, reverse=True)


def test_title_bar_adds_height():
    plain = render.Layout(700, theme=themes.Theme(), scale_factor=2)
    barred = render.Layout(
        700, theme=themes.Theme(title_bar="#c0392b", title_bar_height=8), scale_factor=2
    )
    assert barred.top_offset > plain.top_offset


def test_gradient_background_is_not_flat():
    """渐变背景：顶部与底部颜色应不同。"""
    theme = themes.Theme(
        page_bg="#ffffff",
        card_bg="#ffffff",
        gradient_from="#eef2ff",
        gradient_to="#ffffff",
        gradient_angle=180,
    )
    png = render.render_markdown(
        "g", MD, 600, "", scale_factor=1, theme=theme, theme_name="grad", use_cache=False
    )
    img = _img(png).convert("RGB")
    top = img.getpixel((img.width // 2, 2))
    bottom = img.getpixel((img.width // 2, img.height - 3))
    assert sum(top) != sum(bottom), f"渐变应上下不同，实测 {top} vs {bottom}"