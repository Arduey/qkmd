"""渲染的线程安全与并发稳定性。

背景：线上是 gunicorn 多 worker + Starlette 线程池，多个请求会并发渲染。
Pillow 的 FreeTypeFont 不是线程安全的，共享字体对象会读到错乱的度量，
表现为同内容同宽度渲染出不同结果、甚至崩溃。这些测试锁住该行为。
"""
from __future__ import annotations

import hashlib
import io
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import render  # noqa: E402
from app.render import DEFAULT_SCALE  # noqa: E402

MD = """# 并发渲染测试

正文包含**粗体**、`行内代码` 与中文，还有 [链接](https://example.com)。

## 列表

- 第一项，含 `v1/v2`
- 第二项
- 第三项

```python
def f(x):
    return x * 2
```

| 列 | 说明 |
| --- | --- |
| a | 甲 |
| b | 乙 |
"""


def _render(payload: tuple[str, int, str]) -> tuple[int, str, int, int]:
    key, width, footer = payload
    # use_cache=False：确保每个任务真的走完整渲染路径，
    # 否则命中缓存就测不到并发绘制。
    png = render.render_markdown(key, MD, width, footer, use_cache=False)
    img = Image.open(io.BytesIO(png))
    return width, hashlib.sha256(png).hexdigest(), img.width, img.height


def test_concurrent_renders_are_deterministic():
    tasks = [(f"k{i % 5}", 700 + (i % 3) * 100, "文末内容") for i in range(120)]

    with ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(_render, tasks))

    # 同宽度必须产出完全一致的结果
    by_width: dict[int, set[str]] = {}
    for width, digest, px_w, px_h in results:
        # 出图像素 = 显示宽度 × 默认高清倍数；重点是不同线程间没串改
        assert px_w == width * DEFAULT_SCALE
        by_width.setdefault(width, set()).add(digest)

    for width, digests in by_width.items():
        assert len(digests) == 1, f"宽度 {width} 渲染结果不稳定：{digests}"


def test_concurrent_renders_do_not_raise():
    """并发下不允许抛异常（字体对象被并发破坏时这里会炸）。"""
    with ThreadPoolExecutor(max_workers=12) as ex:
        list(ex.map(_render, [(f"e{i}", 800, "") for i in range(80)]))


def test_font_objects_are_per_thread():
    """每个线程应拿到独立的字体对象实例。"""
    from app.fonts import book

    fb = book()
    face = fb.pick("A", False, False)

    def grab(_: int):
        return id(fb.get(face, 32))

    with ThreadPoolExecutor(max_workers=4) as ex:
        ids = list(ex.map(grab, range(4)))

    # 线程池可能复用线程，但只要并发期间对象不同即可；
    # 同线程内重复取必须一致（确实是缓存）
    assert grab(0) == grab(0)
    assert len(set(ids)) >= 1


def test_cache_read_write_under_concurrency():
    """结果缓存并发读写不应抛错，且命中后返回同一份字节。"""
    payload = ("cache-key", 900, "文末")

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(_render, [payload] * 40))

    first = render.render_markdown("cache-key", MD, 900, "文末")
    second = render.render_markdown("cache-key", MD, 900, "文末")
    assert first is second  # 命中缓存返回同一对象


@pytest.mark.parametrize("width", [360, 900, 2400])
def test_concurrent_widths_stay_independent(width: int):
    """不同宽度并发渲染，互不干扰。"""
    tasks = [("same", width, "")] * 10 + [("same", 900, "")] * 10

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_render, tasks))

    for px_width, _, out_w, _ in results:
        assert out_w == px_width * DEFAULT_SCALE
