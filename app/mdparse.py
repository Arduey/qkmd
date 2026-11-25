"""Markdown → 中间块结构。

只用 markdown-it-py 的 token 流，不引入 HTML；
渲染层拿到的是一组强类型块，方便按像素排版。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from markdown_it import MarkdownIt


@dataclass
class Span:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    strike: bool = False
    link: bool = False


@dataclass
class Heading:
    level: int
    spans: list[Span] = field(default_factory=list)


@dataclass
class Paragraph:
    spans: list[Span] = field(default_factory=list)


@dataclass
class CodeBlock:
    text: str
    lang: str = ""


@dataclass
class ListBlock:
    ordered: bool
    start: int = 1
    items: list[list["Block"]] = field(default_factory=list)


@dataclass
class Quote:
    blocks: list["Block"] = field(default_factory=list)


@dataclass
class HR:
    pass


@dataclass
class Table:
    header: list[list[Span]] = field(default_factory=list)
    rows: list[list[list[Span]]] = field(default_factory=list)
    aligns: list[str] = field(default_factory=list)


Block = Heading | Paragraph | CodeBlock | ListBlock | Quote | HR | Table


def _md() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False})
    md.enable("table")
    md.enable("strikethrough")
    return md


_MD = _md()


def _inline_spans(token) -> list[Span]:
    spans: list[Span] = []
    bold = italic = strike = link = 0
    for child in token.children or []:
        t = child.type
        if t == "strong_open":
            bold += 1
        elif t == "strong_close":
            bold = max(0, bold - 1)
        elif t == "em_open":
            italic += 1
        elif t == "em_close":
            italic = max(0, italic - 1)
        elif t == "s_open":
            strike += 1
        elif t == "s_close":
            strike = max(0, strike - 1)
        elif t == "link_open":
            link += 1
        elif t == "link_close":
            link = max(0, link - 1)
        elif t in ("text", "code_inline"):
            text = child.content
            if not text:
                continue
            spans.append(
                Span(
                    text=text,
                    bold=bold > 0,
                    italic=italic > 0,
                    code=t == "code_inline",
                    strike=strike > 0,
                    link=link > 0,
                )
            )
        elif t in ("softbreak", "hardbreak"):
            spans.append(Span(text="\n"))
        elif t == "image":
            alt = child.content or ""
            if alt:
                spans.append(Span(text=f"[图片: {alt}]", italic=True))
        elif t == "html_inline":
            continue
    return spans


def _cell_spans(token) -> list[Span]:
    for child in token.children or []:
        if child.type == "inline":
            return _inline_spans(child)
    return []


def parse(text: str) -> list[Block]:
    tokens = _MD.parse(text or "")
    blocks, _ = _parse_blocks(tokens, 0, set())
    return blocks


_CLOSE = {
    "heading_open": "heading_close",
    "paragraph_open": "paragraph_close",
    "bullet_list_open": "bullet_list_close",
    "ordered_list_open": "ordered_list_close",
    "list_item_open": "list_item_close",
    "blockquote_open": "blockquote_close",
    "table_open": "table_close",
    "thead_open": "thead_close",
    "tbody_open": "tbody_close",
    "tr_open": "tr_close",
}


def _parse_blocks(tokens, i: int, stops: set[str]) -> tuple[list[Block], int]:
    out: list[Block] = []
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        t = tok.type
        if t in stops:
            return out, i

        if t == "heading_open":
            level = int(tok.tag[1]) if tok.tag[1:].isdigit() else 1
            spans: list[Span] = []
            i += 1
            while i < n and tokens[i].type != "heading_close":
                if tokens[i].type == "inline":
                    spans = _inline_spans(tokens[i])
                i += 1
            out.append(Heading(level=level, spans=spans))
            i += 1
            continue

        if t == "paragraph_open":
            spans = []
            i += 1
            while i < n and tokens[i].type != "paragraph_close":
                if tokens[i].type == "inline":
                    spans = _inline_spans(tokens[i])
                i += 1
            out.append(Paragraph(spans=spans))
            i += 1
            continue

        if t in ("fence", "code_block"):
            out.append(CodeBlock(text=tok.content.rstrip("\n"), lang=(tok.info or "").strip()))
            i += 1
            continue

        if t == "hr":
            out.append(HR())
            i += 1
            continue

        if t in ("bullet_list_open", "ordered_list_open"):
            ordered = t.startswith("ordered")
            start = 1
            if ordered:
                try:
                    start = int(tok.attrGet("start") or 1)
                except (TypeError, ValueError):
                    start = 1
            close = _CLOSE[t]
            items: list[list[Block]] = []
            i += 1
            while i < n and tokens[i].type != close:
                if tokens[i].type == "list_item_open":
                    sub, i = _parse_blocks(tokens, i + 1, {"list_item_close"})
                    if i < n:
                        i += 1
                    items.append(sub)
                else:
                    i += 1
            out.append(ListBlock(ordered=ordered, start=start, items=items))
            i += 1
            continue

        if t == "blockquote_open":
            sub, i = _parse_blocks(tokens, i + 1, {"blockquote_close"})
            if i < n:
                i += 1
            out.append(Quote(blocks=sub))
            continue

        if t == "table_open":
            i, table = _parse_table(tokens, i + 1)
            out.append(table)
            continue

        i += 1
    return out, i


def _parse_table(tokens, i: int) -> tuple[int, Table]:
    header: list[list[Span]] = []
    rows: list[list[list[Span]]] = []
    aligns: list[str] = []
    n = len(tokens)
    in_head = False
    while i < n and tokens[i].type != "table_close":
        tok = tokens[i]
        if tok.type == "thead_open":
            in_head = True
        elif tok.type == "thead_close":
            in_head = False
        elif tok.type in ("th_open", "td_open"):
            style = tok.attrGet("style") or ""
            if in_head:
                align = "left"
                if "center" in style:
                    align = "center"
                elif "right" in style:
                    align = "right"
                aligns.append(align)
            cell = _cell_spans(tokens[i + 1]) if i + 1 < n else []
            if in_head:
                header.append([Span(text=s.text, bold=True, code=s.code, link=s.link) for s in cell])
            else:
                rows.append([])
            i += 1
            continue
        elif tok.type == "tr_open":
            if not in_head:
                rows.append([])
        elif tok.type == "inline" and not in_head:
            if not rows:
                rows.append([])
            rows[-1].append(_inline_spans(tok))
        i += 1
    rows = [r for r in rows if r]
    width = max([len(header)] + [len(r) for r in rows] + [0])
    for r in rows:
        while len(r) < width:
            r.append([])
    while len(header) < width:
        header.append([])
    while len(aligns) < width:
        aligns.append("left")
    return i + 1, Table(header=header, rows=rows, aligns=aligns)


def plain_text(blocks: list[Block]) -> str:
    """给缓存键用：把块结构压成一个稳定的字符串。"""
    parts: list[str] = []
    for b in blocks:
        if isinstance(b, Heading):
            parts.append(f"h{b.level}:" + "".join(s.text for s in b.spans))
        elif isinstance(b, Paragraph):
            parts.append("p:" + "".join(s.text for s in b.spans))
        elif isinstance(b, CodeBlock):
            parts.append("c:" + b.text)
        elif isinstance(b, HR):
            parts.append("hr")
        elif isinstance(b, ListBlock):
            for item in b.items:
                parts.append("li:" + plain_text(item))
        elif isinstance(b, Quote):
            parts.append("q:" + plain_text(b.blocks))
        elif isinstance(b, Table):
            parts.append("t:" + "|".join("".join(s.text for s in c) for c in b.header))
            for r in b.rows:
                parts.append("tr:" + "|".join("".join(s.text for s in c) for c in r))
    return "\n".join(parts)
