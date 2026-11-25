"""渲染引擎测试：出图、宽度、中英文覆盖、空内容兜底。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import render  # noqa: E402

SAMPLE = """# 标题一

正文包含**粗体**、*斜体*、`行内代码` 与 [链接](https://getquicker.net)。

## 列表

- 第一项
- 第二项，含 `v1/v2` 协议

1. 有序一
2. 有序二

> 引用文字，用于检查左侧竖线与缩进。

```python
def hi(name: str) -> str:
    return f"hi {name}"
```

| 参数 | 说明 |
| --- | --- |
| width | 宽度 |
| footer | 文末 |

---

末段。
"""


def _open(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def test_renders_png_with_requested_width():
    png = render.render_markdown("a", SAMPLE, 900, "**文末**固定内容", scale_factor=1)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = _open(png)
    assert img.width == 900
    assert img.height > 400


@pytest.mark.parametrize("width", [360, 600, 1200, 2400])
def test_width_is_honoured(width: int):
    img = _open(render.render_markdown(f"w{width}", SAMPLE, width, "", scale_factor=1))
    assert img.width == width


def test_width_is_clamped():
    assert _open(render.render_markdown("lo", SAMPLE, 10, "", scale_factor=1)).width == render.MIN_WIDTH
    assert _open(render.render_markdown("hi", SAMPLE, 9999, "", scale_factor=1)).width == render.MAX_WIDTH


# ---------- 高清倍数 ----------

@pytest.mark.parametrize("factor", [1, 2, 3, 4])
def test_scale_multiplies_pixels(factor: int):
    """出图像素 = 显示宽度 × 倍数。"""
    img = _open(render.render_markdown(f"s{factor}", SAMPLE, 600, "", scale_factor=factor))
    assert img.width == 600 * factor


def test_scale_keeps_layout_identical():
    """倍数只提高像素密度，版式比例不变：放大 2x 后宽高比应一致。

    允许少量误差：换行位置按取整后的像素测量，1x 与 2x 的取整差异
    会让某一行差一两个字，进而让总高度有几十像素的偏差。
    """
    a = _open(render.render_markdown("r", SAMPLE, 900, "", scale_factor=1))
    b = _open(render.render_markdown("r", SAMPLE, 900, "", scale_factor=2))
    assert b.width == a.width * 2
    # 高度比例接近 2 倍即可（放宽到 3%，覆盖换行取整误差）
    assert abs(b.height - a.height * 2) / (a.height * 2) < 0.03
    # 宽高比基本一致 => 排版没有变形
    assert abs(b.height / b.width - a.height / a.width) < 0.03


def test_scale_is_clamped():
    too_big = _open(render.render_markdown("c1", SAMPLE, 600, "", scale_factor=99))
    assert too_big.width == 600 * render.MAX_SCALE

    too_small = _open(render.render_markdown("c2", SAMPLE, 600, "", scale_factor=0))
    assert too_small.width == 600 * render.MIN_SCALE


def test_scale_respects_canvas_cap():
    """超大宽度 × 大倍数不能渲出巨图，要有硬上限。"""
    img = _open(render.render_markdown("cap", SAMPLE, 2400, "", scale_factor=4))
    assert img.width <= render.MAX_CANVAS_WIDTH


def test_default_scale_is_hd():
    """默认就应该是高清，否则默认配置下放大看会模糊。"""
    assert render.DEFAULT_SCALE >= 2
    img = _open(render.render_markdown("d", SAMPLE, 900, ""))
    assert img.width == 900 * render.DEFAULT_SCALE


def test_empty_content_falls_back_to_placeholder():
    """内容为空时按「# 内容暂未创建」渲染，并且文末照旧追加。"""
    with_footer = _open(render.render_markdown("e", "", 700, "文末内容"))
    without = _open(render.render_markdown("e", "", 700, ""))
    # 文末内容带来额外高度
    assert with_footer.height > without.height


def test_footer_changes_output():
    a = render.render_markdown("f", "正文", 800, "文末 A")
    b = render.render_markdown("f", "正文", 800, "文末 B")
    assert a != b


def test_cache_is_keyed_on_content_width_footer():
    a = render.render_markdown("k", "同一段", 800, "")
    b = render.render_markdown("k", "同一段", 800, "")
    assert a is b  # 命中缓存返回同一对象
    c = render.render_markdown("k", "同一段", 820, "")
    assert c is not a


def test_fonts_cover_cjk_and_symbols():
    from app.fonts import book

    fb = book()
    sample = "乐乐授权动作文档说明测试内容宽度文末·—…“”《》→✓①②─┌⚠★●※§℃±×÷≈≠≤≥"
    missing = [ch for ch in sample if ord(ch) not in fb._cov.get(fb.pick(ch, False, False).key, ())]
    assert missing == []


def test_monospace_falls_back_for_cjk():
    from app.fonts import book

    fb = book()
    assert fb.pick("a", False, True).mono is True
    assert fb.pick("中", False, True).mono is False  # 中文回退到无衬线，避免豆腐块
