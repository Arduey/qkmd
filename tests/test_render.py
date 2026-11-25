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
    png = render.render_markdown("a", SAMPLE, 900, "**文末**固定内容")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = _open(png)
    assert img.width == 900
    assert img.height > 400


@pytest.mark.parametrize("width", [360, 600, 1200, 2400])
def test_width_is_honoured(width: int):
    img = _open(render.render_markdown(f"w{width}", SAMPLE, width, ""))
    assert img.width == width


def test_width_is_clamped():
    assert _open(render.render_markdown("lo", SAMPLE, 10, "")).width == render.MIN_WIDTH
    assert _open(render.render_markdown("hi", SAMPLE, 9999, "")).width == render.MAX_WIDTH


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
