"""内置卡片主题。

参考 md2card 的思路：同一份 Markdown，换一套样式就是另一种调性的卡片。
这里把「CSS 能表达的样式」收敛成 Theme 的参数，用纯 Pillow 绘制实现。

设计约束：
* 所有尺寸写的是 CSS px，绘制时统一乘高清倍数，所以同一主题在
  1x/2x/3x 下版式完全一致，只是像素更密（不会因为加宽/加倍数而变形）。
* 只做静态样式（颜色/字号/间距/圆角/边框/渐变），不做 :hover 之类的交互态。
"""
from __future__ import annotations

from .render import Theme

# 主题 id -> (中文名, 一句话说明)
THEME_META: dict[str, tuple[str, str]] = {
    "default": ("简约白", "干净的通明白底，接近 GitHub 文档"),
    "paper": ("纸感米黄", "暖白纸底 + 衬线标题，像书页"),
    "dark": ("深色", "深灰底浅字，适合截图贴到 dark 界面"),
    "magazine": ("杂志", "大标题 + 顶部色条，视觉冲击强"),
    "mint": ("薄荷", "淡青底 + 绿色强调，清爽"),
    "mono": ("黑白", "纯黑白灰，极简，适合正式说明"),
    "green": ("自然绿", "还原 md2card 自然风：绿标题、虚线卡片、圆形序号"),
    "linear": ("Linear 暗色", "官方色板：四级深灰分层 + 品牌紫强调 + Inter 紧凑排版"),
}

THEMES: dict[str, Theme] = {
    "default": Theme(),
    "paper": Theme(
        page_bg="#fbf8f1",
        card_bg="#fbf8f1",
        fg="#3b352b",
        fg_muted="#8a8070",
        link="#a2673a",
        heading_color="#2f2a22",
        border="#ded5c4",
        border_soft="#ebe4d7",
        code_bg="#f3ece0",
        code_fg="#4a4335",
        quote_bar="#c9b998",
        quote_fg="#7a7160",
        quote_bg="#f5efe4",
        table_head="#f3ece0",
        table_zebra="#f8f3e9",
        font_size=16.0,
        line_height=1.75,
        h1_size=28.0,
        h2_size=23.0,
        h3_size=19.5,
        padding=38.0,
        para_gap=15.0,
    ),
    "dark": Theme(
        page_bg="#14161a",
        card_bg="#14161a",
        fg="#e6e8eb",
        fg_muted="#9aa3ad",
        link="#6cb6ff",
        heading_color="#f2f4f7",
        border="#2c3138",
        border_soft="#22262c",
        code_bg="#1c2026",
        code_fg="#dfe3e8",
        quote_bar="#3a4149",
        quote_fg="#a9b2bc",
        quote_bg="#1a1e24",
        table_head="#1c2026",
        table_zebra="#181c21",
        font_size=16.0,
        line_height=1.7,
        padding=36.0,
    ),
    "magazine": Theme(
        page_bg="#ffffff",
        card_bg="#ffffff",
        fg="#1a1a1a",
        fg_muted="#6b6b6b",
        link="#c0392b",
        heading_color="#111111",
        border="#e0e0e0",
        border_soft="#eeeeee",
        code_bg="#f5f5f5",
        quote_bar="#c0392b",
        quote_fg="#444444",
        quote_bg="#fafafa",
        table_head="#f5f5f5",
        font_size=16.5,
        line_height=1.72,
        h1_size=36.0,
        h2_size=26.0,
        h3_size=20.5,
        padding=44.0,
        title_bar="#c0392b",
        title_bar_height=6.0,
        para_gap=16.0,
    ),
    "mint": Theme(
        page_bg="#f2fbf7",
        card_bg="#f2fbf7",
        fg="#22443a",
        fg_muted="#6c8d80",
        link="#0f9d76",
        heading_color="#14453a",
        border="#cfe8dd",
        border_soft="#e0f0e9",
        code_bg="#e4f5ee",
        code_fg="#1d4a3d",
        quote_bar="#7fd1b3",
        quote_fg="#4a7566",
        quote_bg="#e9f7f1",
        table_head="#e4f5ee",
        table_zebra="#eef9f4",
        font_size=16.0,
        line_height=1.68,
        padding=36.0,
    ),
    "mono": Theme(
        page_bg="#ffffff",
        card_bg="#ffffff",
        fg="#111111",
        fg_muted="#777777",
        link="#111111",
        heading_color="#000000",
        border="#d8d8d8",
        border_soft="#e8e8e8",
        code_bg="#f4f4f4",
        code_fg="#111111",
        quote_bar="#bbbbbb",
        quote_fg="#555555",
        quote_bg="#fafafa",
        table_head="#f4f4f4",
        font_size=16.0,
        line_height=1.65,
        h1_size=28.0,
        h2_size=22.0,
        h3_size=18.5,
        padding=34.0,
    ),

    # 还原用户给出的 md2card 风格 CSS（能还原的部分）
    "green": Theme(
        page_bg="#f9fcf7",
        card_bg="#f9fcf7",
        fg="#555555",
        fg_muted="#7a8a7c",
        link="#4caf50",
        heading_color="#4caf50",
        border="#c8e6c9",
        border_soft="#e8f5e9",
        code_bg="#ffffff",
        code_fg="#4caf50",
        quote_bar="#a5d6a7",
        quote_fg="#4caf50",
        quote_bg="#ffffff",
        quote_radius=12.0,
        quote_shadow=True,
        quote_bar_width=4.0,
        table_head="#f9fcf7",
        table_zebra="#f9fcf7",
        table_border="#4caf50",
        table_border_style="dashed",
        table_align="center",
        table_radius=10.0,
        table_shadow=True,
        font_size=15.0,
        line_height=1.65,
        h1_size=26.0,
        h2_size=22.0,
        h3_size=18.0,
        h_scale=1.0,
        padding=30.0,
        para_gap=10.0,
        card_radius=30.0,
        radius=10.0,
        bullet_char="🍃",
        bullet_color="#4caf50",
        ordered_bullet=True,
        ordered_bullet_bg="#a5d6a7",
        ordered_bullet_fg="#ffffff",
        list_item_border="#4caf50",
        list_item_border_style="dashed",
        list_item_bg="#ffffff",
    ),

    # Linear 官方配色（取自 linear.app 的 CSS 变量）
    #   背景四级分层 --color-bg-level-0..3: #08090a / #0f1011 / #141516 / #191a1b
    #   前景 --color-fg-primary #f7f8f8 / secondary #d0d6e0 / tertiary #8a8f98 / quaternary #62666d
    #   品牌紫 --color-accent #7170ff，链接 --color-link-primary #828fff
    #   边框 --color-border-primary #23252a / secondary #34343a
    "linear": Theme(
        # 页面底色用 level-1，卡片用 level-2，形成轻微层次（Linear 的典型做法）
        page_bg="#0f1011",
        card_bg="#141516",
        # 文字层级
        fg="#f7f8f8",
        fg_muted="#8a8f98",
        link="#828fff",
        heading_color="#f7f8f8",
        # 边框：Linear 的边框都很克制
        border="#23252a",
        border_soft="#1c1c1f",
        # 代码块用更亮的 level-3
        code_bg="#191a1b",
        code_fg="#e2e4e7",
        # 引用
        quote_bar="#7170ff",
        quote_fg="#d0d6e0",
        quote_bg="#141516",
        quote_radius=6.0,
        quote_bar_width=3.0,
        # 表格：表头 level-3，隔行微弱
        table_head="#191a1b",
        table_zebra="#141516",
        table_border="#23252a",
        table_border_style="solid",
        table_align="left",
        table_radius=8.0,
        # 排版：Linear 字号紧凑，正文 15px、行高 1.6
        font_size=15.0,
        line_height=1.6,
        h1_size=25.0,
        h2_size=20.0,
        h3_size=17.0,
        # 间距：Linear 更紧凑
        padding=32.0,
        para_gap=12.0,
        block_gap=4.0,
        # 圆角：Linear 用 8px 系
        radius=6.0,
        card_radius=10.0,
        # 列表：紫色小圆点，干净
        bullet_char="•",
        bullet_color="#7170ff",
        # Linear 用 Inter 字体（西文），中文自动回退 Noto Sans SC
        font_family="inter",
    ),
}

DEFAULT_THEME = "default"


def get(name: str | None) -> Theme:
    """按 id 取主题，未知 id 回退默认。"""
    return THEMES.get((name or "").strip() or DEFAULT_THEME, THEMES[DEFAULT_THEME])


def resolve(name: str | None) -> str:
    """把任意输入规整成合法主题 id。"""
    key = (name or "").strip()
    return key if key in THEMES else DEFAULT_THEME


def choices() -> list[tuple[str, str, str]]:
    """给模板下拉框用：[(id, 中文名, 说明)]。"""
    return [(k, *THEME_META.get(k, (k, ""))) for k in THEMES]
