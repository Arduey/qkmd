"""Markdown → PNG 渲染。

设计要点：
* 宽度固定（后台可调），版式以 900px 为基准等比缩放；
* 两遍走：先布局出绘制指令与总高度，再一次性画到画布上；
* 字体按字符回退（中文 Noto Sans SC / 代码 DejaVu Sans Mono）。
"""
from __future__ import annotations

import hashlib
import io
import re
import threading
from dataclasses import dataclass, field
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from . import mdparse
from .fonts import book

BASE_WIDTH = 900
MIN_WIDTH = 360
MAX_WIDTH = 2400

# 高清倍数：宽度表示「显示宽度」，倍数只提高像素密度，版式比例不变。
# 1x 时正文 16px（高分屏放大看会发虚），2x 出图 1800px 但看上去仍是 900px 的版式。
DEFAULT_SCALE = 2
MIN_SCALE = 1
MAX_SCALE = 4
# 输出画布的硬上限，防止 2400px × 4x 渲出 9600px 的巨图把内存打爆
MAX_CANVAS_WIDTH = 6000

_cache: dict[str, bytes] = {}
_CACHE_MAX = 96
# 结果缓存在线程池里会被并发读写，Pillow 渲染本身也必须串行化保护字体的度量状态
_lock = threading.RLock()


@dataclass(frozen=True)
class Theme:
    """一套卡片样式。

    对应 CSS 能表达的一个子集：颜色、字号、行高、间距、圆角、边框、背景。
    这里存的是「CSS px」（逻辑尺寸），绘制时再乘高清倍数，
    所以同一主题在 1x/2x/3x 下版式完全一致，只是像素更密。
    """

    # 颜色
    fg: str = "#1f2328"
    fg_muted: str = "#59636e"
    link: str = "#0969da"
    border: str = "#d1d9e0"
    border_soft: str = "#e6eaef"
    code_bg: str = "#f6f8fa"
    code_fg: str = "#1f2328"
    quote_bar: str = "#d1d9e0"
    quote_fg: str = "#59636e"
    quote_bg: str = "#f9fafb"
    table_head: str = "#f6f8fa"
    table_zebra: str = "#fbfcfd"
    card_bg: str = "#ffffff"
    page_bg: str = "#ffffff"

    # 背景（渐变为空则用纯色 page_bg）
    gradient_from: str = ""
    gradient_to: str = ""
    gradient_angle: int = 180  # 180 = 从上到下

    # 排版（CSS px，不含倍数）
    font_size: float = 16.0
    line_height: float = 1.65
    h1_size: float = 30.0
    h2_size: float = 24.0
    h3_size: float = 20.0
    h_scale: float = 1.0  # 一次性缩放所有标题字号
    letter_spacing: float = 0.0
    heading_color: str = ""  # 空则用 fg

    # 间距（CSS px）
    padding: float = 34.0
    para_gap: float = 14.0
    block_gap: float = 4.0

    # 外观
    radius: float = 8.0  # 代码块/表格圆角
    card_radius: float = 0.0  # 卡片外框圆角，0 = 直角
    card_border: str = ""  # 空则不描边
    card_border_width: float = 1.0
    card_shadow: bool = False
    mono_family: str = "mono"  # mono / sans
    font_family: str = "sans"  # sans / inter（inter 用于 Linear 风格西文）
    title_bar: str = ""  # 顶部色条颜色，空则无
    title_bar_height: float = 0.0

    # ---- 列表 ----
    bullet_char: str = "•"  # 无序列表符号，可用 emoji（如 🍃）
    bullet_color: str = ""  # 空则用 fg
    ordered_bullet: bool = False  # 有序列表画圆形序号徽章
    ordered_bullet_bg: str = "#a5d6a7"
    ordered_bullet_fg: str = "#ffffff"
    list_item_border: str = ""  # 列表项虚线/实线框（如 #4caf50）
    list_item_border_style: str = "dashed"  # dashed / solid
    list_item_bg: str = ""  # 列表项底色，空则透明
    list_item_align: str = "left"  # 列表项内文字对齐

    # ---- 表格 ----
    table_border: str = ""  # 空则只用横线
    table_border_style: str = "solid"  # solid / dashed
    table_align: str = "left"  # 单元格对齐
    table_radius: float = 6.0
    table_shadow: bool = False

    # ---- 引用 ----
    quote_radius: float = 0.0  # 右侧圆角（CSS 的 0 12px 12px 0）
    quote_shadow: bool = False
    quote_bar_width: float = 3.5
    quote_padding_y: float = 10.0  # 引用块上下留白（文字垂直居中）
    quote_center: bool = False  # 引用块文字是否水平居中（默认左对齐；垂直居中由 quote_padding_y 保证）


@dataclass
class Word:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    strike: bool = False
    link: bool = False


@dataclass
class Op:
    kind: str
    x: float
    y: float
    w: float = 0.0
    h: float = 0.0
    color: str = "#000000"
    radius: float = 0.0
    words: list[Word] = field(default_factory=list)
    size: int = 16
    mono: bool = False
    ascent: int = 0
    # 描边（虚线/实线）
    stroke: bool = False
    width: float = 1.0
    dashed: bool = False
    # 阴影：模糊半径与偏移
    shadow: bool = False
    shadow_blur: float = 6.0
    shadow_dy: float = 2.0
    # 圆形（徽章）
    ellipse: bool = False


_ASCII_TOKEN = re.compile(r"[A-Za-z0-9_@#$%&*+\-/=\\.:;,?!'\"()\[\]{}<>|~^`]+|\s+|.", re.S)


def split_words(text: str) -> list[str]:
    out: list[str] = []
    for m in _ASCII_TOKEN.finditer(text):
        out.append(m.group(0))
    return out


def flatten(spans: list[mdparse.Span]) -> list[Word]:
    words: list[Word] = []
    for span in spans:
        if span.text == "\n":
            words.append(Word(text="\n", bold=span.bold))
            continue
        for tok in split_words(span.text):
            words.append(
                Word(
                    text=tok,
                    bold=span.bold,
                    italic=span.italic,
                    code=span.code,
                    strike=span.strike,
                    link=span.link,
                )
            )
    return words


class Layout:
    def __init__(self, width: int, theme: Theme | None = None, scale_factor: int = 1) -> None:
        self.theme = theme or Theme()
        # 三个概念分开，别再混在一起：
        #   width      卡片宽度（CSS px），只决定「一行能放多少字」，不影响字号
        #   factor     像素密度倍数，字号与间距按它放大（保证高清不糊）
        #   canvas_w   实际画布像素宽 = width × factor
        self.width = max(MIN_WIDTH, min(MAX_WIDTH, int(width)))
        self.factor = max(MIN_SCALE, min(MAX_SCALE, int(scale_factor)))
        self.canvas_w = min(MAX_CANVAS_WIDTH, self.width * self.factor)
        # 被画布上限压回时的实际倍数
        self.effective_factor = self.canvas_w / self.width
        # 字号只跟倍数有关：加宽卡片不会让字变大，只会让一行放更多字
        self.scale = self.effective_factor
        self.pad = self.theme.padding * self.scale
        self.content_w = self.canvas_w - 2 * self.pad
        self.ops: list[Op] = []
        # 顶部色条占位，内容从它下面开始
        self.top_offset = (
            self.theme.title_bar_height * self.scale if self.theme.title_bar else 0.0
        )
        self.y = float(self.pad + self.top_offset)
        self._fb = book()

    # ---------- 尺寸 ----------
    def fs(self, size: float) -> int:
        """逻辑字号（CSS px）→ 实际像素字号。只乘倍数，不乘宽度。"""
        return max(9, round(size * self.scale))

    def body_fs(self) -> int:
        return self.fs(self.theme.font_size)

    def heading_fs(self, level: int) -> int:
        t = self.theme
        base = {1: t.h1_size, 2: t.h2_size, 3: t.h3_size}.get(
            level, t.h3_size if level > 3 else t.h1_size
        )
        if level >= 4:
            base = t.font_size + max(0.0, 4.0 - (level - 4))
        return self.fs(base * t.h_scale)

    def px(self, v: float) -> float:
        return v * self.scale

    def line_h(self, size: int, mono: bool = False) -> float:
        return self._fb.line_height(size, False, mono) * 1.16

    def ascent(self, size: int, mono: bool = False) -> int:
        face = self._fb.pick("A", False, mono, self.theme.font_family)
        return self._fb.get(face, size).getmetrics()[0]

    def measure(self, text: str, size: int, mono: bool = False, bold: bool = False) -> float:
        return self._fb.measure(text, size, bold, mono, self.theme.font_family)

    # ---------- 基础绘制 ----------
    def text_run(
        self,
        x: float,
        top: float,
        words: list[Word],
        size: int,
        color: str,
        mono: bool = False,
    ) -> None:
        if not words:
            return
        asc = self.ascent(size, mono)
        self.ops.append(
            Op(
                kind="run",
                x=x,
                y=top + asc,
                words=words,
                size=size,
                color=color,
                mono=mono,
                ascent=asc,
            )
        )

    def rect(self, x: float, y: float, w: float, h: float, color: str, radius: float = 0.0) -> None:
        self.ops.append(Op(kind="rect", x=x, y=y, w=w, h=h, color=color, radius=radius))

    def rect_outline(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        color: str,
        radius: float = 0.0,
        width: float = 1.0,
        dashed: bool = False,
        shadow: bool = False,
    ) -> None:
        """描边框。dashed 用短线段手绘（Pillow 没有虚线描边）。"""
        self.ops.append(
            Op(
                kind="rect",
                x=x,
                y=y,
                w=w,
                h=h,
                color=color,
                radius=radius,
                stroke=True,
                width=max(1.0, width),
                dashed=dashed,
                shadow=shadow,
            )
        )

    def rect_shadow(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        color: str,
        radius: float = 0.0,
        blur: float = 6.0,
    ) -> None:
        """带柔和阴影的实心矩形（近似 CSS box-shadow）。"""
        self.ops.append(
            Op(
                kind="rect",
                x=x,
                y=y,
                w=w,
                h=h,
                color=color,
                radius=radius,
                shadow=True,
                shadow_blur=blur,
            )
        )

    def circle(self, cx: float, cy: float, r: float, color: str) -> None:
        """圆形填充（用于有序列表的序号徽章）。"""
        self.ops.append(
            Op(kind="ellipse", x=cx - r, y=cy - r, w=2 * r, h=2 * r, color=color)
        )

    def line(self, x: float, y: float, w: float, color: str | None = None, thickness: float = 1.0) -> None:
        self.ops.append(
            Op(kind="line", x=x, y=y, w=w, h=thickness, color=color or self.theme.border)
        )

    def space(self, h: float) -> None:
        self.y += h

    # ---------- 换行 ----------
    def wrap(
        self,
        words: list[Word],
        max_w: float,
        size: int,
        mono: bool = False,
    ) -> list[list[Word]]:
        lines: list[list[Word]] = []
        cur: list[Word] = []
        cur_w = 0.0
        for w in words:
            if w.text == "\n":
                lines.append(cur)
                cur, cur_w = [], 0.0
                continue
            ww = self.measure(w.text, size, mono or w.code, w.bold)
            if not cur and w.text.isspace():
                continue  # 行首空白丢掉
            if cur_w + ww <= max_w or not cur:
                if ww > max_w and not cur:
                    # 超长不可断词：按字符硬切
                    buf = ""
                    bw = 0.0
                    for ch in w.text:
                        cw = self.measure(ch, size, mono or w.code, w.bold)
                        if bw + cw > max_w and buf:
                            lines.append([Word(buf, w.bold, w.italic, w.code, w.strike, w.link)])
                            buf, bw = ch, cw
                        else:
                            buf += ch
                            bw += cw
                    if buf:
                        cur = [Word(buf, w.bold, w.italic, w.code, w.strike, w.link)]
                        cur_w = bw
                    continue
                cur.append(w)
                cur_w += ww
            else:
                lines.append(cur)
                cur = [] if w.text.isspace() else [w]
                cur_w = 0.0 if w.text.isspace() else ww
        if cur:
            lines.append(cur)
        return lines or [[]]

    def draw_lines(
        self,
        words: list[Word],
        x: float,
        max_w: float,
        size: int,
        color: str,
        mono: bool = False,
        line_gap: float = 1.16,
        align: str = "left",
    ) -> float:
        lines = self.wrap(words, max_w, size, mono)
        asc = self.ascent(size, mono)
        lh = self._fb.line_height(size, False, mono) * line_gap
        for line in lines:
            top = self.y
            # 居中：按本行实际宽度算出左偏移
            line_x = x
            if align == "center" and line:
                lw = sum(self.measure(w.text, size, mono or w.code, w.bold) for w in line)
                line_x = x + max(0.0, (max_w - lw) / 2)
            elif align == "right" and line:
                lw = sum(self.measure(w.text, size, mono or w.code, w.bold) for w in line)
                line_x = x + max(0.0, max_w - lw)
            if any(w.code for w in line):
                # 行内代码底色
                cx = line_x
                for w in line:
                    ww = self.measure(w.text, size, mono or w.code, w.bold)
                    if w.code:
                        self.rect(
                            cx - self.px(1),
                            top + self.px(1),
                            ww + self.px(2),
                            lh - self.px(2),
                            self.theme.code_bg,
                            self.px(4),
                        )
                    cx += ww
            self.text_run(line_x, top, line, size, color, mono)
            # 链接下划线 / 删除线
            cx = line_x
            for w in line:
                ww = self.measure(w.text, size, mono or w.code, w.bold)
                if w.link and not w.code:
                    self.ops.append(
                        Op(
                            kind="under",
                            x=cx,
                            y=top + asc + self.px(2),
                            w=ww,
                            h=max(1.0, self.px(1)),
                            color=self.theme.link,
                        )
                    )
                if w.strike:
                    self.ops.append(
                        Op(
                            kind="under",
                            x=cx,
                            y=top + asc - self.px(size * 0.32),
                            w=ww,
                            h=max(1.0, self.px(1)),
                            color=color,
                        )
                    )
                cx += ww
            self.y += lh
        return self.y

    # ---------- 块渲染 ----------
    def blocks(
        self,
        items: list[mdparse.Block],
        x: float,
        width: float,
        marker: str | None = None,
        marker_color: str | None = None,
        align: str = "left",
    ) -> None:
        t = self.theme
        first = True
        for b in items:
            if isinstance(b, mdparse.Heading):
                lvl = max(1, min(6, b.level))
                fs = self.heading_fs(lvl)
                head_color = t.heading_color or t.fg
                if self.y > self.pad + 1 or not first:
                    self.space(fs * (0.9 if b.level <= 2 else 0.7))
                words = [Word(w.text, bold=True, code=w.code, link=w.link) for w in flatten(b.spans)]
                start_y = self.y
                if first and marker:
                    self.text_run(x, start_y, [Word(marker, bold=True)], fs, marker_color or head_color)
                self.draw_lines(
                    words,
                    x + (self.px(24) if first and marker else 0),
                    width - (self.px(24) if first and marker else 0),
                    fs,
                    head_color,
                    align=align,
                )
                if b.level <= 2:
                    self.space(self.px(6))
                    self.line(x, self.y, width, t.border_soft, max(1.0, self.px(1)))
                    self.space(self.px(10))
                self.space(self.px(t.block_gap))
                first = False
                continue

            if isinstance(b, mdparse.Paragraph):
                words = flatten(b.spans)
                if first and marker:
                    self.text_run(x, self.y, [Word(marker)], self.body_fs(), marker_color or t.fg)
                self.draw_lines(
                    words,
                    x + (self.px(24) if first and marker else 0),
                    width - (self.px(24) if first and marker else 0),
                    self.body_fs(),
                    t.fg,
                    align=align,
                )
                self.space(self.px(t.para_gap))
                first = False
                continue

            if isinstance(b, mdparse.CodeBlock):
                self.space(self.px(2))
                self._code_block(b, x, width)
                self.space(self.px(t.para_gap))
                first = False
                continue

            if isinstance(b, mdparse.HR):
                self.space(self.px(10))
                self.line(x, self.y, width, t.border, max(1.0, self.px(1)))
                self.space(self.px(16))
                first = False
                continue

            if isinstance(b, mdparse.Quote):
                self.space(self.px(2))
                bar_x = x
                bar_w = max(2.0, self.px(t.quote_bar_width))
                inner_x = x + bar_w + self.px(12)
                inner_w = width - bar_w - self.px(16)
                start = self.y
                # 记住文字的起始位置：底色必须画在文字「下面」，
                # 否则渲染时底色矩形会盖住已追加的文字（曾经就是这样导致引用块空白）
                text_from = len(self.ops)
                # 引用块文字水平居中；上下留白让它垂直居中
                vpad = self.px(t.quote_padding_y)
                self.y += vpad
                content_top = self.y
                self.blocks(
                    b.blocks, inner_x, inner_w, align="center" if t.quote_center else "left"
                )
                # blocks() 末尾会额外加段间距，扣掉它才能让上下留白相等。
                # 注意不能按 t.para_gap 扣：实际加的是 self.px(t.para_gap)，
                # 且不同主题字号不同，用实际差值更可靠。
                trailing = self.px(t.para_gap)
                content_bottom = max(content_top, self.y - trailing)
                content_h = content_bottom - content_top

                # 墨迹垂直居中。文字用基线定位，字形墨迹相对行框并不上下对称：
                #   layout 起点 -> 墨迹顶 = asc + bbox.top
                #   layout 起点 -> 墨迹底 = asc + bbox.bottom
                # 下留白要补上这段不对称量，墨迹才会在块内真正居中。
                fs = self.body_fs()
                asc = self.ascent(fs)
                line_h = self._fb.line_height(fs, False, False) * 1.16
                face = self._fb.pick("字", False, False, t.font_family)
                bb = self._fb.get(face, fs).getbbox("字", anchor="ls")
                ink_top = asc + bb[1]
                ink_bottom = asc + bb[3]
                skew = (line_h - ink_bottom) - ink_top
                bottom_pad = max(0.0, vpad - skew)
                block_h = vpad + content_h + bottom_pad

                self.y = start + block_h

                bg_ops: list[Op] = []
                if t.quote_bg:
                    if t.quote_shadow:
                        before = len(self.ops)
                        self.rect_shadow(
                            bar_x, start, width, block_h, t.quote_bg, self.px(t.quote_radius), self.px(6)
                        )
                        bg_ops.extend(self.ops[before:])
                        del self.ops[before:]
                    before = len(self.ops)
                    self.rect(bar_x, start, width, block_h, t.quote_bg, self.px(t.quote_radius))
                    bg_ops.extend(self.ops[before:])
                    del self.ops[before:]
                # 左侧竖条（quote_bar 置空可关闭，居中卡片样式通常不需要）
                if t.quote_bar:
                    before = len(self.ops)
                    self.rect(bar_x, start, bar_w, block_h, t.quote_bar, self.px(1.5))
                    bg_ops.extend(self.ops[before:])
                    del self.ops[before:]

                # 插到文字之前
                self.ops[text_from:text_from] = bg_ops
                self.space(self.px(6))
                first = False
                continue

            if isinstance(b, mdparse.ListBlock):
                self._list_block(b, x, width, first and marker is not None, marker, marker_color)
                self.space(self.px(6))
                first = False
                continue

            if isinstance(b, mdparse.Table):
                self._table_block(b, x, width)
                self.space(self.px(t.para_gap))
                first = False
                continue

    def _code_block(self, b: mdparse.CodeBlock, x: float, width: float) -> None:
        size = self.fs(self.theme.font_size * 0.85)
        pad = self.px(12)
        inner_w = width - 2 * pad
        lh = self._fb.line_height(size, False, True) * 1.35
        rows: list[str] = []
        for raw in b.text.split("\n"):
            if not raw:
                rows.append("")
                continue
            cur = ""
            cur_w = 0.0
            for ch in raw:
                cw = self.measure(ch, size, True)
                if cur_w + cw > inner_w and cur:
                    rows.append(cur)
                    cur, cur_w = ch, cw
                else:
                    cur += ch
                    cur_w += cw
            rows.append(cur)
        rows = rows or [""]
        box_h = len(rows) * lh + 2 * pad
        self.rect(x, self.y, width, box_h, self.theme.code_bg, self.px(8))
        ty = self.y + pad
        for row in rows:
            if row:
                self.text_run(x + pad, ty, [Word(row, code=True)], size, self.theme.fg, True)
            ty += lh
        self.y += box_h

    def _list_block(
        self,
        b: mdparse.ListBlock,
        x: float,
        width: float,
        has_marker: bool,
        outer_marker: str | None,
        marker_color: str | None,
    ) -> None:
        t = self.theme
        bullet_r = self.px(1.5)
        if t.bullet_char and t.bullet_char != "•":
            bullet_r = self.px(2.0)  # emoji 符号占位宽一点
        # 有序列表的圆形徽章直径
        badge_d = self.px(22)
        indent = max(badge_d + self.px(12), self.px(22))

        for idx, item in enumerate(b.items):
            use_outer = has_marker and idx == 0 and outer_marker
            marker = outer_marker if use_outer else (
                str(b.start + idx) if b.ordered else t.bullet_char
            )

            # 列表项外框（虚线/实线）+ 底色
            has_box = bool(t.list_item_border or t.list_item_bg)
            box_top = self.y
            box_left = x - self.px(6)
            box_w = width + self.px(12)

            if b.ordered and t.ordered_bullet:
                # 圆形序号徽章
                cy = self.y + self.line_h(self.body_fs()) / 2 + self.px(2)
                self.circle(x - self.px(2) + badge_d / 2, cy, badge_d / 2, t.ordered_bullet_bg)
                num_size = max(9, int(round(badge_d * 0.5)))
                num_w = self.measure(marker, num_size, False, True)
                self.text_run(
                    x - self.px(2) + badge_d / 2 - num_w / 2,
                    cy - self.line_h(num_size) / 2,
                    [Word(marker, bold=True)],
                    num_size,
                    t.ordered_bullet_fg,
                )
                text_from = len(self.ops)
                self.blocks(item, x + indent, width - indent)
            else:
                text_from = len(self.ops)
                self.blocks(
                    item,
                    x,
                    width,
                    marker=marker,
                    marker_color=marker_color or (t.bullet_color or None),
                )

            if not item:
                self.y += self.line_h(self.body_fs())

            # 列表项底色/边框必须插到文字之前，否则会把文字盖住
            if has_box:
                h = self.y - box_top + self.px(4)
                box_ops: list[Op] = []
                if t.list_item_bg:
                    before = len(self.ops)
                    self.rect(box_left, box_top - self.px(3), box_w, h, t.list_item_bg, self.px(10))
                    box_ops.extend(self.ops[before:])
                    del self.ops[before:]
                if t.list_item_border:
                    before = len(self.ops)
                    self.rect_outline(
                        box_left,
                        box_top - self.px(3),
                        box_w,
                        h,
                        t.list_item_border,
                        self.px(10),
                        max(1.0, self.px(1)),
                        dashed=(t.list_item_border_style == "dashed"),
                    )
                    box_ops.extend(self.ops[before:])
                    del self.ops[before:]
                self.ops[text_from:text_from] = box_ops
                self.space(self.px(4))

    def _table_block(self, b: mdparse.Table, x: float, width: float) -> None:
        size = self.fs(self.theme.font_size * 0.91)
        cell_pad = self.px(9)
        cols = len(b.header)
        if cols == 0:
            return
        self.space(self.px(2))
        # 先按内容估算列宽
        natural: list[float] = []
        for c in range(cols):
            wmax = 0.0
            cells = [b.header[c]] + [r[c] for r in b.rows if c < len(r)]
            for cell in cells:
                words = flatten(cell)
                one = "".join(w.text for w in words)
                wmax = max(wmax, self.measure(one, size, False, True))
            natural.append(wmax + 2 * cell_pad)
        total = sum(natural)
        if total <= width:
            extra = (width - total) / cols
            col_w = [n + extra for n in natural]
        else:
            min_w = self.px(70)
            flex = [max(min_w, n) for n in natural]
            s = sum(flex)
            col_w = [max(min_w, w * width / s) for w in flex]
            scale = width / sum(col_w)
            col_w = [w * scale for w in col_w]

        # 逐行测量高度
        def row_height(cells: list[list[mdparse.Span]]) -> tuple[int, list[list[list[Word]]]]:
            wrapped: list[list[list[Word]]] = []
            max_lines = 1
            for c in range(cols):
                spans = cells[c] if c < len(cells) else []
                words = flatten(spans)
                lines = self.wrap(words, col_w[c] - 2 * cell_pad, size)
                wrapped.append(lines)
                max_lines = max(max_lines, len(lines))
            lh = self._fb.line_height(size, False, False) * 1.2
            return round(max_lines * lh + 2 * cell_pad), wrapped

        head_h, head_rows = row_height(b.header)
        body = [row_height(r) for r in b.rows]
        table_h = head_h + sum(h for h, _ in body)
        top = self.y
        t = self.theme

        def draw_cell_text(
            lines: list[list[Word]], cx: float, cy: float, cell_w: float, bold: bool = False
        ) -> None:
            """按主题对齐方式画单元格文字。"""
            align = t.table_align
            for line in lines:
                if not line:
                    continue
                words = [Word(w.text, bold=bold or w.bold, code=w.code) for w in line]
                line_w = sum(self.measure(w.text, size, w.code, w.bold) for w in words)
                if align == "center":
                    tx = cx + (cell_w - line_w) / 2
                elif align == "right":
                    tx = cx + cell_w - cell_pad - line_w
                else:
                    tx = cx + cell_pad
                self.text_run(tx, cy, words, size, t.fg)
                cy += self._fb.line_height(size) * 1.2

        # 表头底色 + 隔行底色先铺（这样虚线框能盖在上面）
        shadow_on = t.table_shadow
        if shadow_on:
            self.rect_shadow(x, top, width, table_h, t.card_bg or t.page_bg, self.px(t.table_radius), self.px(6))
        self.rect(x, top, width, head_h, t.table_head, self.px(t.table_radius))

        # 表头
        cx = x
        for c in range(cols):
            draw_cell_text(head_rows[c], cx, top + cell_pad, col_w[c], bold=True)
            cx += col_w[c]

        y = top + head_h
        self.line(x, y, width, t.border, max(1.0, self.px(1)))

        for i, (h, wrapped) in enumerate(body):
            # 隔行变色（对应 tr:nth-child(even)）
            if t.table_zebra and i % 2 == 1:
                self.rect(x, y, width, h, t.table_zebra)
            cx = x
            for c in range(cols):
                draw_cell_text(wrapped[c], cx, y + cell_pad, col_w[c])
                cx += col_w[c]
            y += h
            self.line(x, y, width, t.border_soft, max(1.0, self.px(1)))

        # 外框（可虚线，对应 border: 1px dashed）
        if t.table_border:
            self.rect_outline(
                x,
                top,
                width,
                table_h,
                t.table_border,
                self.px(t.table_radius),
                max(1.0, self.px(1)),
                dashed=(t.table_border_style == "dashed"),
            )
        self.y = y

    # ---------- 出图 ----------
    def _background(self, w: int, h: int) -> Image.Image:
        """背景：有渐变画渐变，否则纯色。"""
        t = self.theme
        if t.gradient_from and t.gradient_to:
            img = _linear_gradient(w, h, t.gradient_from, t.gradient_to, t.gradient_angle)
        else:
            img = Image.new("RGB", (w, h), t.page_bg)
        # 卡片底色（与页面底色不同时铺一层，形成卡片感）
        if t.card_bg and t.card_bg.lower() != (t.page_bg or "").lower():
            draw = ImageDraw.Draw(img)
            r = t.card_radius * self.scale
            if r > 0:
                draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=t.card_bg)
            else:
                draw.rectangle([0, 0, w - 1, h - 1], fill=t.card_bg)
        return img

    def render(self) -> bytes:
        t = self.theme
        pad_bottom = self.pad
        # 顶部色条占用的高度
        bar_h = t.title_bar_height * self.scale if t.title_bar else 0.0
        total_h = int(round(self.y + pad_bottom + bar_h))
        w = int(self.canvas_w)
        img = self._background(w, total_h)
        draw = ImageDraw.Draw(img)

        # 顶部色条
        if t.title_bar and bar_h > 0:
            draw.rectangle([0, 0, w, bar_h], fill=t.title_bar)

        # 卡片描边
        if t.card_border:
            bw = max(1, round(t.card_border_width * self.scale))
            r = t.card_radius * self.scale
            box = [bw / 2, bw / 2, w - 1 - bw / 2, total_h - 1 - bw / 2]
            if r > 0:
                draw.rounded_rectangle(box, radius=r, outline=t.card_border, width=bw)
            else:
                draw.rectangle(box, outline=t.card_border, width=bw)

        fb = self._fb
        for op in self.ops:
            if op.kind == "rect":
                r = op.radius
                box = [op.x, op.y, op.x + op.w, op.y + op.h]
                if op.shadow:
                    _draw_soft_shadow(draw, img, box, r, op.shadow_blur, op.shadow_dy)
                if op.stroke:
                    if op.dashed:
                        _draw_dashed_box(draw, box, r, op.color, op.width)
                    else:
                        if r > 0:
                            draw.rounded_rectangle(box, radius=r, outline=op.color, width=max(1, round(op.width)))
                        else:
                            draw.rectangle(box, outline=op.color, width=max(1, round(op.width)))
                elif r > 0:
                    draw.rounded_rectangle(box, radius=r, fill=op.color)
                else:
                    draw.rectangle(box, fill=op.color)
            elif op.kind == "ellipse":
                box = [op.x, op.y, op.x + op.w, op.y + op.h]
                draw.ellipse(box, fill=op.color)
            elif op.kind in ("line", "under"):
                draw.rectangle([op.x, op.y, op.x + op.w, op.y + max(1.0, op.h)], fill=op.color)
            elif op.kind == "run":
                cx = op.x
                for w in op.words:
                    chunks = fb.segments(
                        w.text, w.bold, op.mono or w.code, self.theme.font_family
                    )
                    for face, text in chunks:
                        if not text:
                            continue
                        f = fb.get(face, op.size)
                        draw.text((cx, op.y), text, font=f, fill=op.color, anchor="ls")
                        cx += f.getlength(text)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True, compress_level=6)
        return buf.getvalue()


def _draw_soft_shadow(
    draw: ImageDraw.ImageDraw,
    img: Image.Image,
    box: list[float],
    radius: float,
    blur: float,
    dy: float,
    alpha: int = 26,
) -> None:
    """近似 CSS box-shadow：在矩形下方画一层高斯模糊的暗色。

    Pillow 没有真正的阴影，做法是：
    1. 造一张比目标大一圈的透明图上画一个圆角矩形
    2. 高斯模糊后按 alpha 叠到原图
    这能还原出「柔和投影」的观感，成本可控。
    """
    x0, y0, x1, y1 = box
    b = max(1, int(round(blur * 1.6)))
    sw = max(1, int(round(x1 - x0)) + b * 2)
    sh = max(1, int(round(y1 - y0)) + b * 2)
    layer = Image.new("L", (sw, sh), 0)
    d = ImageDraw.Draw(layer)
    inner = [b, b, b + max(1, int(round(x1 - x0))) - 1, b + max(1, int(round(y1 - y0))) - 1]
    if radius > 0:
        d.rounded_rectangle(inner, radius=radius, fill=alpha)
    else:
        d.rectangle(inner, fill=alpha)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    # 叠到原图上（只压暗，不改变色相）
    shadow = Image.new("RGB", layer.size, (120, 130, 140))
    img.paste(
        Image.composite(shadow, img.crop((
            int(round(x0 - b)),
            max(0, int(round(y0 - b + dy))),
            int(round(x0 - b)) + sw,
            max(0, int(round(y0 - b + dy))) + sh,
        )), layer),
        (int(round(x0 - b)), int(round(y0 - b + dy))),
        layer,
    )


def _draw_dashed_box(
    draw: ImageDraw.ImageDraw,
    box: list[float],
    radius: float,
    color: str,
    width: float,
    dash: float = 5.0,
    gap: float = 4.0,
) -> None:
    """手绘虚线矩形框（Pillow 不支持虚线描边）。

    圆角矩形用四条直边近似：视觉上足够，实现简单可靠。
    """
    x0, y0, x1, y1 = box
    w = max(1, int(round(width)))

    def seg_h(xa: float, xb: float, y: float) -> None:
        cur = xa
        while cur < xb:
            end = min(cur + dash, xb)
            draw.rectangle([cur, y, end, y + w - 1], fill=color)
            cur = end + gap

    def seg_v(ya: float, yb: float, x: float) -> None:
        cur = ya
        while cur < yb:
            end = min(cur + dash, yb)
            draw.rectangle([x, cur, x + w - 1, end], fill=color)
            cur = end + gap

    ins = 1 if radius > 0 else 0
    seg_h(x0 + ins, x1 - ins, y0)
    seg_h(x0 + ins, x1 - ins, y1 - w)
    seg_v(y0 + ins, y1 - ins, x0)
    seg_v(y0 + ins, y1 - ins, x1 - w)


def _hex_rgb(color: str) -> tuple[int, int, int]:
    c = (color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (255, 255, 255)
    try:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except ValueError:
        return (255, 255, 255)


def _linear_gradient(
    w: int, h: int, start: str, end: str, angle: int = 180
) -> Image.Image:
    """线性渐变背景。angle: 180 从上到下，0 从左到右。"""
    a, b = _hex_rgb(start), _hex_rgb(end)
    # 只做水平/垂直/对角三档，够用且实现简单
    deg = angle % 360
    if deg in (0, 180):
        axis = h
    elif deg in (90, 270):
        axis = w
    else:
        axis = max(w, h)

    ramp = Image.new("RGB", (1, axis))
    px = ramp.load()
    for i in range(axis):
        t = i / max(1, axis - 1)
        px[0, i] = (
            round(a[0] + (b[0] - a[0]) * t),
            round(a[1] + (b[1] - a[1]) * t),
            round(a[2] + (b[2] - a[2]) * t),
        )

    if deg in (0, 180):
        grad = ramp.resize((w, h), Image.BILINEAR)
        if deg == 0:  # 从下往上
            grad = grad.transpose(Image.FLIP_TOP_BOTTOM)
        return grad
    if deg in (90, 270):
        grad = ramp.resize((h, w), Image.BILINEAR).transpose(Image.ROTATE_90)
        if deg == 270:
            grad = grad.transpose(Image.FLIP_LEFT_RIGHT)
        return grad.resize((w, h), Image.BILINEAR)
    # 对角：先做垂直渐变再旋转贴到画布
    grad = ramp.resize((w, h), Image.BILINEAR)
    return grad.rotate(-(deg - 180), resample=Image.BILINEAR, expand=False)


def cache_key(
    action_id: str,
    content: str,
    width: int,
    footer: str,
    scale_factor: int = 1,
    theme: str = "",
) -> str:
    h = hashlib.sha256()
    h.update(action_id.encode("utf-8"))
    h.update(b"\x00")
    h.update(content.encode("utf-8"))
    h.update(b"\x00")
    h.update(str(width).encode())
    h.update(b"\x00")
    h.update(footer.encode("utf-8"))
    h.update(b"\x00")
    # 倍数不同输出像素不同，必须进缓存键
    h.update(str(scale_factor).encode())
    h.update(b"\x00")
    # 主题不同输出完全不同，也必须进缓存键
    h.update(theme.encode("utf-8"))
    return h.hexdigest()


def render_markdown(
    action_id: str,
    content: str,
    width: int,
    footer: str = "",
    *,
    scale_factor: int = DEFAULT_SCALE,
    theme: Theme | None = None,
    theme_name: str = "",
    use_cache: bool = True,
) -> bytes:
    """把文档（正文 + 固定文末）渲染为 PNG 字节。

    width 决定卡片有多宽（一行放多少字），字号由主题固定，不随宽度变化；
    文字超出宽度会自动换行。scale_factor 只提高像素密度，版式比例不变。

    同步 CPU 密集操作，必须在线程池里调用（路由用同步 def 即可），
    否则会阻塞事件循环，让同一个 worker 上的其它请求排队。
    """
    key = cache_key(action_id, content, width, footer, scale_factor, theme_name)
    if use_cache:
        with _lock:
            hit = _cache.get(key)
        if hit is not None:
            return hit

    body = (content or "").strip() or "# 内容暂未创建"
    blocks = mdparse.parse(body)
    tail = (footer or "").strip()
    if tail:
        blocks = blocks + [mdparse.HR()] + mdparse.parse(tail)

    layout = Layout(width, theme=theme, scale_factor=scale_factor)
    layout.blocks(blocks, layout.pad, layout.content_w)
    png = layout.render()

    if use_cache:
        with _lock:
            if len(_cache) >= _CACHE_MAX:
                _cache.pop(next(iter(_cache)))
            _cache[key] = png
    return png


@lru_cache(maxsize=2)
def _noop(_: int) -> int:
    return 0
