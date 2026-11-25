"""公开路由：域名/动作id 直接返回该文档渲染出的 PNG。"""
from __future__ import annotations

import re

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy import select

from .. import config, db, render, themes
from ..models import Document
from ..sitesettings import footer as _footer, scale as _scale, width as _width

router = APIRouter()

# 允许动作 id 里出现点、下划线、连字符；排除其它后台前缀
RESERVED = {"admin", "login", "logout", "install", "static", "healthz", "favicon.ico", "robots.txt", "api"}
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

PLACEHOLDER = "# 内容暂未创建"


def placeholder_image() -> bytes:
    name = _default_theme()
    return render.render_markdown(
        "__missing__",
        PLACEHOLDER,
        _width(),
        _footer(),
        scale_factor=_scale(),
        theme=themes.get(name),
        theme_name=name,
    )


def _png(data: bytes, etag: str | None = None) -> Response:
    headers = {
        "Cache-Control": "public, max-age=60",
        "X-Content-Type-Options": "nosniff",
    }
    if etag:
        headers["ETag"] = f'"{etag}"'
    return Response(content=data, media_type="image/png", headers=headers)


@router.get("/{action_id}", include_in_schema=False)
def document_image(request: Request, action_id: str) -> Response:
    """同步 def：内部是同步 DB 查询 + CPU 密集渲染。

    FastAPI 会把同步路由放到线程池执行，不会阻塞事件循环；
    若写成 async def，图一多就会让同 worker 的其它请求排队。
    """
    if action_id in RESERVED or not NAME_RE.match(action_id):
        return _png(placeholder_image())

    content = ""
    doc_theme = None
    try:
        with db.session() as s:
            doc = s.scalar(select(Document).where(Document.action_id == action_id))
            if doc is not None:
                doc_theme = doc.theme
                if doc.content:
                    content = doc.content
    except Exception:
        # 数据库暂时不可用时也要能出图，按「内容暂未创建」处理
        content = ""

    width, footer, scale = _width(), _footer(), _scale()
    # 单篇指定了样式就优先用它，否则跟随后台全局默认
    theme_name = themes.resolve(doc_theme or _default_theme())
    theme = themes.get(theme_name)

    # 倍数与主题都必须进 ETag，否则改了设置客户端还拿旧图
    etag = render.cache_key(action_id, content, width, footer, scale, theme_name)[:32]

    inm = request.headers.get("if-none-match")
    if inm and inm.strip('"') == etag:
        return Response(status_code=304, headers={"ETag": f'"{etag}"', "Cache-Control": "public, max-age=60"})

    return _png(
        render.render_markdown(
            action_id,
            content,
            width,
            footer,
            scale_factor=scale,
            theme=theme,
            theme_name=theme_name,
        ),
        etag,
    )


def _default_theme() -> str:
    from ..sitesettings import default_theme

    return default_theme()
