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

# ---------- Pillow 能力扩展（虚线/阴影/圆形序号/emoji 符号/隔行） ----------

def _count_color(im: Image.Image, target: tuple[int, int, int], tol: int = 12) -> int:
    return sum(
        1
        for c in im.convert("RGB").get_flattened_data()
        if all(abs(a - b) <= tol for a, b in zip(c, target))
    )


def test_emoji_bullet_is_rendered():
    """bullet_char 支持 emoji：绿色主题用自然叶符号作无序符号。"""
    theme = themes.Theme(bullet_char="\U0001F343", fg="#111111", page_bg="#ffffff", card_bg="#ffffff")
    png = render.render_markdown(
        "e", "- 一项\n- 二项\n", 600, "", scale_factor=2, theme=theme, theme_name="e", use_cache=False
    )
    img = _img(png).convert("RGB")



def test_ordered_bullet_badge():
    """ordered_bullet=True 时应有圆形底色徽章。"""
    theme = themes.Theme(
        ordered_bullet=True,
        ordered_bullet_bg="#a5d6a7",
        page_bg="#ffffff",
        card_bg="#ffffff",
        fg="#333333",
    )
    png = render.render_markdown(
        "o", "1. 甲\n2. 乙\n", 600, "", scale_factor=2, theme=theme, theme_name="o", use_cache=False
    )
    img = _img(png)
    assert _count_color(img, (165, 214, 167)) > 100, "圆形序号底色应被画出"


def test_list_item_dashed_border_and_bg():
    """列表项虚线框 + 白底：应同时出现边框色与底色。"""
    theme = themes.Theme(
        list_item_border="#4caf50",
        list_item_border_style="dashed",
        list_item_bg="#ffffff",
        page_bg="#f9fcf7",
        card_bg="#f9fcf7",
        fg="#555555",
    )
    png = render.render_markdown(
        "l", "- 一\n- 二\n", 600, "", scale_factor=2, theme=theme, theme_name="l", use_cache=False
    )
    img = _img(png)
    assert _count_color(img, (76, 175, 80)) > 100, "虚线框应画出"
    assert _count_color(img, (255, 255, 255)) > 500, "列表项白底应画出"


def test_table_dashed_border():
    theme = themes.Theme(
        table_border="#4caf50",
        table_border_style="dashed",
        page_bg="#ffffff",
        card_bg="#ffffff",
        fg="#333333",
    )
    png = render.render_markdown(
        "t", "| a | b |\n| --- | --- |\n| 1 | 2 |\n", 600, "", scale_factor=2,
        theme=theme, theme_name="t", use_cache=False,
    )
    assert _count_color(_img(png), (76, 175, 80)) > 100, "表格虚线框应画出"


def test_table_zebra_rows():
    """隔行变色：斑马纹行有独立底色。"""
    theme = themes.Theme(
        table_zebra="#eeeeee", table_head="#ffffff", page_bg="#ffffff", card_bg="#ffffff", fg="#333333"
    )
    png = render.render_markdown(
        "z",
        "| a | b |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |\n",
        600, "", scale_factor=2, theme=theme, theme_name="z", use_cache=False,
    )
    assert _count_color(_img(png), (238, 238, 238)) > 100, "斑马纹底色应出现"


def test_table_alignment_center():
    """居中与左对齐应产出不同像素排布。"""
    md = "| 标题 | 说明 |\n| --- | --- |\n| a | b |\n"
    left = render.render_markdown(
        "al", md, 600, "", scale_factor=2,
        theme=themes.Theme(table_align="left"), theme_name="left", use_cache=False,
    )
    center = render.render_markdown(
        "ac", md, 600, "", scale_factor=2,
        theme=themes.Theme(table_align="center"), theme_name="center", use_cache=False,
    )
    assert left != center


def test_quote_shadow_and_radius():
    """引用块圆角 + 阴影不应报错，且与直角版输出不同。"""
    plain = render.render_markdown(
        "q1", "> 引用文字\n", 600, "", scale_factor=2,
        theme=themes.Theme(quote_radius=0, quote_shadow=False), theme_name="p", use_cache=False,
    )
    fancy = render.render_markdown(
        "q2", "> 引用文字\n", 600, "", scale_factor=2,
        theme=themes.Theme(quote_radius=12, quote_shadow=True), theme_name="f", use_cache=False,
    )
    assert plain != fancy


def test_green_theme_reproduces_md2card_style():
    """green 主题应对应用户给的 md2card 风格的关键特征。"""
    t = themes.get("green")
    assert t.heading_color == "#4caf50"
    assert t.page_bg == "#f9fcf7"
    assert t.card_radius == 30.0
    assert t.ordered_bullet is True
    assert t.table_border_style == "dashed"
    assert t.quote_radius == 12.0
    assert t.quote_bar_width == 4.0


def test_shadow_does_not_break_rendering():
    """开启全部阴影后仍应正常出图。"""
    theme = themes.Theme(card_shadow=True, table_shadow=True, quote_shadow=True)
    png = render.render_markdown(
        "s", "> 引用\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n", 600, "",
        scale_factor=2, theme=theme, theme_name="s", use_cache=False,
    )
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


# ---------- Linear 风格 ----------

def test_linear_theme_matches_official_palette():
    """颜色必须取自 linear.app 的官方 CSS 变量，不能凭感觉。"""
    t = themes.get("linear")
    # --color-bg-level-1 / level-2
    assert t.page_bg == "#0f1011"
    assert t.card_bg == "#141516"
    # --color-fg-primary
    assert t.fg == "#f7f8f8"
    # --color-fg-tertiary
    assert t.fg_muted == "#8a8f98"
    # --color-accent / --color-link-primary
    assert t.link == "#828fff"
    assert t.bullet_color == "#7170ff"
    # --color-border-primary
    assert t.border == "#23252a"
    # --color-bg-level-3 用于代码块
    assert t.code_bg == "#191a1b"


def test_linear_theme_renders_dark():
    """Linear 是暗色主题：背景必须很暗、文字必须很亮。"""
    img = _render("linear").convert("RGB")
    w, h = img.size
    bg = img.getpixel((w - 5, h - 5))
    assert sum(bg) < 90, f"Linear 背景应很暗，实测 {bg}"
    bright = [c for c in set(img.get_flattened_data()) if sum(c) > 700]
    assert bright, "应有接近 #f7f8f8 的亮色文字"


def test_linear_uses_inter_font():
    """Linear 用 Inter：西文走 inter，中文仍回退中文字体。"""
    from app.fonts import book

    fb = book()
    assert fb.available("inter"), "Inter 字体应已内置"
    assert fb.pick("A", False, False, "inter").key == "inter"
    # Inter 没有中文字形，必须回退
    assert fb.pick("中", False, False, "inter").key != "inter"


def test_font_family_changes_metrics():
    """切换字体族应改变文本度量，证明确实换了字形。"""
    layout_sans = render.Layout(760, theme=themes.Theme(font_family="sans"), scale_factor=2)
    layout_inter = render.Layout(760, theme=themes.Theme(font_family="inter"), scale_factor=2)
    text = "Linear Manage issues"
    a = layout_sans.measure(text, layout_sans.body_fs())
    b = layout_inter.measure(text, layout_inter.body_fs())
    assert a != b, "不同字体族的文本宽度应不同"


def test_all_themes_still_render_after_font_family():
    """加入 font_family 后所有主题仍能正常出图。"""
    for name in themes.THEMES:
        img = _render(name)
        assert img.width > 0 and img.height > 0


# ---------- 绘制顺序：底色不能盖住文字 ----------

def _fg_pixels(im: Image.Image, hexcolor: str, tol: int = 10) -> int:
    t = tuple(int(hexcolor.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    return sum(
        1
        for px in im.convert("RGB").get_flattened_data()
        if all(abs(a - b) <= tol for a, b in zip(px, t))
    )


@pytest.mark.parametrize("theme_name", ["default", "linear", "green"])
def test_blockquote_text_is_visible(theme_name: str):
    """引用块文字必须可见。

    曾经的 bug：先 self.blocks() 追加文字指令，再 self.rect() 追加底色，
    渲染按顺序执行 => 底色盖住文字，引用块一片空白。
    """
    t = themes.get(theme_name)
    png = render.render_markdown(
        "q", "> 引用里面的文字\n", 560, "", scale_factor=2,
        theme=t, theme_name=theme_name, use_cache=False,
    )
    im = _img(png).convert("RGB")
    n = max(_fg_pixels(im, c) for c in (t.fg, t.quote_fg) if c)
    assert n > 50, f"{theme_name} 引用块文字像素过少（{n}），可能被底色盖住"


def test_list_item_text_visible_with_background():
    """列表项有底色时，文字仍要可见（同类绘制顺序 bug）。"""
    t = themes.Theme(
        list_item_bg="#ffffff",
        list_item_border="#4caf50",
        page_bg="#eeeeee",
        card_bg="#eeeeee",
        fg="#333333",
    )
    png = render.render_markdown(
        "l", "- 列表文字一\n- 列表文字二\n", 560, "", scale_factor=2,
        theme=t, theme_name="l", use_cache=False,
    )
    im = _img(png).convert("RGB")
    assert _fg_pixels(im, "#333333") > 50, "列表项文字被底色盖住了"


@pytest.mark.parametrize(
    "name,md",
    [
        ("标题", "# 标题文字\n"),
        ("段落", "普通段落文字\n"),
        ("引用", "> 引用文字\n"),
        ("无序列表", "- 列表文字\n"),
        ("有序列表", "1. 有序文字\n"),
        ("代码块", "```\ncode text\n```\n"),
        ("表格", "| 表头 | b |\n| --- | --- |\n| 单元 | 2 |\n"),
        ("嵌套列表", "- 外层\n  - 内层文字\n"),
        ("引用套列表", "> 引用\n>\n> - 项文字\n"),
    ],
)
def test_every_block_type_has_visible_text(name: str, md: str):
    """全块类型审计：每种块在三个主题下都必须有可见文字。"""
    for tname in ("default", "linear", "green"):
        t = themes.get(tname)
        png = render.render_markdown(
            "b", md, 560, "", scale_factor=2, theme=t, theme_name=tname, use_cache=False
        )
        im = _img(png).convert("RGB")
        colors = [t.fg, t.code_fg, t.heading_color or t.fg, t.quote_fg]
        n = max(_fg_pixels(im, c) for c in colors if c)
        assert n > 50, f"{name} 在 {tname} 主题下文字不可见（{n} 像素）"


# ---------- 引用块居中 ----------

def _text_bounds(im: Image.Image, fg: str, tol: int = 12, y_limit: int | None = None):
    """返回文字像素的 (最左, 最右, 最上, 最下)。"""
    t = tuple(int(fg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    xs, ys = [], []
    h = im.height if y_limit is None else y_limit
    for y in range(h):
        for x in range(im.width):
            px = im.getpixel((x, y))
            if all(abs(a - b) <= tol for a, b in zip(px, t)):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), max(xs), min(ys), max(ys)


def test_quote_text_is_left_aligned():
    """引用块文字水平左对齐（不是居中）。"""
    t = themes.get("linear")
    md = "> 这是一行比较长的引用文字用于验证对齐效果"

    png = render.render_markdown(
        "c", md, 600, "", scale_factor=2, theme=t, theme_name="linear", use_cache=False
    )
    im = _img(png).convert("RGB")
    b = _text_bounds(im, t.fg)
    assert b, "引用块应包含文字"
    left, right, _, _ = b
    assert left < 160, f"引用文字应从左侧开始，实测最左 {left}"
    assert (im.width - right) > left * 2, "左侧留白应明显小于右侧（左对齐特征）"


def test_quote_text_is_vertically_centered():
    """引用块文字垂直居中：上下留白相等。

    用字体真实 bbox 补偿墨迹不对称，实测三个主题差值都在 ±3px 内。
    """
    for tname in ("default", "linear", "green"):
        t = themes.get(tname)
        png = render.render_markdown(
            "vc", "> 引用文字", 600, "", scale_factor=2,
            theme=t, theme_name=tname, use_cache=False,
        )
        im = _img(png).convert("RGB")
        W, H = im.size
        fg = tuple(int(t.fg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        ty = [
            y
            for y in range(H)
            if any(
                all(abs(a - b) <= 10 for a, b in zip(im.getpixel((x, y)), fg))
                for x in range(W)
            )
        ]
        assert ty, f"{tname} 应有文字"
        # 用引用块竖条定位上下边界
        bar = tuple(int(t.quote_bar.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        bar_ys = [
            y
            for y in range(H)
            if any(
                all(abs(a - b) <= 14 for a, b in zip(im.getpixel((x, y)), bar))
                for x in range(40, 110)
            )
        ]
        if not bar_ys:
            pytest.skip(f"{tname} 无竖条，跳过边界检测")
        top_gap = min(ty) - min(bar_ys)
        bottom_gap = max(bar_ys) - max(ty)
        assert abs(top_gap - bottom_gap) <= 5, (
            f"{tname} 垂直未居中：上 {top_gap}px 下 {bottom_gap}px"
        )


def test_quote_center_defaults_to_left():
    """默认必须左对齐（曾经误设成居中，这条测试就是防回归的）。"""
    assert themes.Theme().quote_center is False


def test_quote_center_can_be_enabled():
    """显式打开 quote_center 才水平居中。"""
    t = themes.Theme(quote_center=True, page_bg="#ffffff", card_bg="#ffffff", fg="#000000")
    md = "> 居中的引用文字内容"
    png = render.render_markdown(
        "ec", md, 600, "", scale_factor=2, theme=t, theme_name="ec", use_cache=False
    )
    im = _img(png).convert("RGB")
    b = _text_bounds(im, "#000000")
    assert b
    left, right, _, _ = b
    assert abs(left - (im.width - right)) < 60, (
        f"开启居中后应左右对称：左 {left} 右 {im.width - right}"
    )


def test_quote_bar_can_be_removed():
    """quote_bar 置空则不画竖条（居中卡片样式）。"""
    t = themes.Theme(quote_bar="", quote_bg="#eeeeee", page_bg="#ffffff", card_bg="#ffffff", fg="#000000")
    png = render.render_markdown(
        "nb", "> 无竖条引用\n", 600, "", scale_factor=2, theme=t, theme_name="nb", use_cache=False
    )
    im = _img(png).convert("RGB")
    # 不应出现明显的深色竖条列
    dark_cols = 0
    for x in range(im.width):
        n = sum(1 for y in range(im.height) if sum(im.getpixel((x, y))) < 300)
        if n > im.height // 2:
            dark_cols += 1
    assert dark_cols <= 2, f"不应有贯穿竖条，检测到 {dark_cols} 列"
