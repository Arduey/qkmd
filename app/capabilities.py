"""Pillow 能做到的视觉能力清单，以及它们对应的 Theme 参数。

写在这里是为了让「能做什么」一目了然，避免反复讨论：
想加风格时对着这张表调参数即可，不需要改渲染代码。

## 可以做（Pillow 原生支持）

| 效果 | 对应参数 | 备注 |
| --- | --- | --- |
| 任意纯色前景/背景 | fg / page_bg / card_bg / *_bg | |
| 线性渐变背景 | gradient_from / gradient_to / gradient_angle | 0/90/180/270 + 对角 |
| 圆角矩形 | radius / card_radius | 代码块、引用、表格、卡片 |
| 描边（含虚线） | border_* / table_border_style | dashed/solid |
| 阴影 | shadow_* | 高斯模糊模拟，效果接近 CSS box-shadow |
| 顶部色条 | title_bar / title_bar_height | |
| 字号/行高/字间距 | font_size / line_height / letter_spacing | |
| 标题分级字号 | h1_size / h2_size / h3_size / h_scale | |
| 列表符号自定义 | bullet_char / ordered_bullet_bg | 可用 emoji 字符（如 🍃） |
| 有序列表圆形序号 | ordered_bullet | 圆圈底色 + 序号 |
| 表格隔行变色 | table_zebra | |
| 表格全边框 | table_border_style | dashed = 虚线框 |
| 引用块色条 + 底色 | quote_bar / quote_bg / quote_fg | |
| 代码块底色 + 圆角 | code_bg / code_fg / radius | |
| 两端对齐 | align | left/center |
| 卡片内边距/段间距 | padding / para_gap / block_gap | |

## 做不了（需要浏览器内核）

| CSS 写法 | 为什么不行 |
| --- | --- |
| `li::before { content: "🍃" }` | 伪元素是浏览器排版概念，没有 DOM 树 |
| `display: grid; grid-template-columns: repeat(2,1fr)` | 没有 CSS 布局引擎，只能手算坐标 |
| `box-shadow: 0 0 10px 5px ...` | 可以近似（高斯模糊），但不如 CSS 精确 |
| `nth-child(even)` | 可以硬编码隔行，但任意选择器不行 |
| 后代选择器、`:hover`、媒体查询 | 需要完整的 CSS 选择器+层叠实现 |
| `linear-gradient(to right, transparent, ...)` | 可近似（径向遮罩），复杂色标不支持 |
| 任意 web 字体加载 | 只能用 assets/fonts 下的字库文件 |

结论：把常见「卡片美化」做扎实，但不追求任意 CSS 兼容。
"""

from __future__ import annotations

# 这份清单只作为文档，不参与运行。
CAPABILITIES: dict[str, list[str]] = {
    "supported": [
        "纯色前景/背景",
        "线性渐变背景（4 向 + 对角）",
        "圆角（可逐块设置）",
        "描边（实线/虚线）",
        "阴影（高斯模糊近似）",
        "顶部色条",
        "字号/行高/字间距",
        "标题分级字号",
        "列表符号自定义（含 emoji）",
        "有序列表圆形序号",
        "表格隔行变色 / 虚线全框",
        "引用块色条 + 底色",
        "代码块底色 + 圆角",
        "对齐方式",
        "内边距/段间距/块间距",
    ],
    "unsupported": [
        "伪元素 ::before/::after",
        "CSS Grid / 多列布局",
        "任意 CSS 选择器与层叠",
        ":hover 等交互态",
        "媒体查询",
        "复杂多色标渐变",
        "外部 web 字体",
    ],
}
