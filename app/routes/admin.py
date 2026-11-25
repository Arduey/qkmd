"""后台：登录、文档列表/编辑/删除、设置、动作名称同步。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Form, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, db, qkapi, render, security, themes
from ..errors import NeedLogin
from ..models import AdminUser, Document
from ..sitesettings import (
    RESERVED_NAMES,
    default_theme as _default_theme,
    footer as _footer,
    scale as _scale,
    site as _site,
    width as _width,
)
from ..templating import current_user, render as render_tpl

router = APIRouter()

ACTION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


# ---------- 依赖 ----------
def require_user(request: Request) -> str:
    user = current_user(request)
    if not user:
        raise NeedLogin()
    return user


def get_db() -> Session:
    with db.session() as s:
        yield s


DB = Annotated[Session, Depends(get_db)]
User = Annotated[str, Depends(require_user)]


# ---------- 登录 / 退出 ----------
@router.get("/login", include_in_schema=False)
def login_page(request: Request) -> Response:
    if not config.is_installed():
        return RedirectResponse("/install", status_code=302)
    if current_user(request):
        return RedirectResponse("/admin", status_code=302)
    return render_tpl("login.html", request=request, title="登录", error=None, username="")


@router.post("/login", include_in_schema=False)
def login_submit(request: Request, db_s: DB, username: str = Form(...), password: str = Form(...)) -> Response:
    if not config.is_installed():
        return RedirectResponse("/install", status_code=302)
    row = db_s.scalar(select(AdminUser).limit(1))
    if not row or not security.safe_equal(row.username, username.strip()) or not security.verify_password(password, row.password_hash):
        return render_tpl(
            "login.html", request=request, title="登录", error="账号或密码不正确。", username=username, status_code=400
        )
    resp = RedirectResponse("/admin", status_code=302)
    resp.set_cookie(
        security.COOKIE_NAME,
        security.make_session(row.username),
        max_age=security.SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return resp


@router.post("/logout", include_in_schema=False)
def logout() -> Response:
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie(security.COOKIE_NAME, path="/")
    return resp


# ---------- 列表 ----------
@router.get("/admin", include_in_schema=False)
def admin_index(request: Request, db_s: DB, user: User) -> Response:
    docs = db_s.scalars(select(Document).order_by(Document.updated_at.desc(), Document.action_id)).all()
    base = str(request.base_url).rstrip("/")
    return render_tpl(
        "admin_list.html",
        request=request,
        title="全部文档",
        active="docs",
        docs=docs,
        base_url=base,
        width=_width(),
        scale=_scale(),
        title_ttl=qkapi.TITLE_TTL_SECONDS // 60,
    )


@router.get("/admin/new", include_in_schema=False)
def admin_new(request: Request, user: User) -> Response:
    return render_tpl(
        "admin_edit.html",
        request=request,
        title="新建文档",
        active="new",
        doc=None,
        action_id="",
        content="",
        width=_width(),
        scale=_scale(),
        theme_name=_default_theme(),
        footer=_footer(),
        is_new=True,
        base_url=str(request.base_url).rstrip("/"),
    )


@router.get("/admin/edit/{action_id}", include_in_schema=False)
def admin_edit(request: Request, db_s: DB, user: User, action_id: str) -> Response:
    doc = db_s.get(Document, action_id)
    return render_tpl(
        "admin_edit.html",
        request=request,
        title=f"编辑 · {action_id}",
        active="docs",
        doc=doc,
        action_id=action_id,
        content=doc.content if doc else "",
        width=_width(),
        scale=_scale(),
        theme_name=_default_theme(),
        footer=_footer(),
        is_new=doc is None,
        base_url=str(request.base_url).rstrip("/"),
    )


# ---------- 保存 / 删除 ----------
@router.post("/admin/save")
def admin_save(
    request: Request,
    db_s: DB,
    user: User,
    action_id: str = Form(""),
    content: str = Form(""),
    original_id: str = Form(""),
) -> Response:
    """保存文档。original_id 非空且与 action_id 不同时，视为改名。"""
    aid = action_id.strip()
    old = original_id.strip()

    if not ACTION_ID_RE.match(aid):
        return JSONResponse({"ok": False, "error": "动作 id 只能包含字母、数字、点、下划线和连字符，且不能以符号开头。"}, status_code=400)
    if aid.lower() in RESERVED_NAMES:
        return JSONResponse({"ok": False, "error": f"「{aid}」是系统保留路径，换一个名字。"}, status_code=400)

    renaming = bool(old) and old != aid

    if not renaming:
        # 普通保存（新建或原地更新）
        doc = db_s.get(Document, aid)
        if doc is None:
            doc = Document(action_id=aid, content=content, title=None)
            db_s.add(doc)
        else:
            doc.content = content
        doc.updated_at = datetime.now()
        db_s.flush()
        return JSONResponse({"ok": True, "action_id": aid, "renamed": False})

    # 改名：action_id 是主键，直接改不靠谱，改为「建新行 → 删旧行」
    if db_s.get(Document, aid) is not None:
        return JSONResponse({"ok": False, "error": f"「{aid}」已经存在，换一个名字。"}, status_code=400)

    src = db_s.get(Document, old)
    if src is None:
        # 旧记录不存在（可能并发删除了），当作新建处理
        doc = Document(action_id=aid, content=content, title=None)
        db_s.add(doc)
        doc.updated_at = datetime.now()
        db_s.flush()
        return JSONResponse({"ok": True, "action_id": aid, "renamed": False})

    # 保留标题与抓取时间，改名不该丢掉名称
    new_doc = Document(
        action_id=aid,
        content=content,
        title=src.title,
        title_fetched_at=src.title_fetched_at,
        created_at=src.created_at,
    )
    new_doc.updated_at = datetime.now()
    db_s.add(new_doc)
    db_s.delete(src)
    db_s.flush()
    return JSONResponse({"ok": True, "action_id": aid, "renamed": True, "old_id": old})


@router.post("/admin/delete/{action_id}")
def admin_delete(request: Request, db_s: DB, user: User, action_id: str) -> Response:
    doc = db_s.get(Document, action_id)
    if doc is not None:
        db_s.delete(doc)
        db_s.flush()
    return RedirectResponse("/admin", status_code=302)


# ---------- 设置 ----------
@router.get("/admin/settings", include_in_schema=False)
def admin_settings(request: Request, user: User, saved: int = Query(0)) -> Response:
    return render_tpl(
        "admin_settings.html",
        request=request,
        title="设置",
        active="settings",
        width=_width(),
        scale=_scale(),
        theme=_default_theme(),
        theme_choices=themes.choices(),
        footer=_footer(),
        brand=str(_site().get("brand") or ""),
        saved=bool(saved),
        base_url=str(request.base_url).rstrip("/"),
    )


@router.post("/admin/settings")
def admin_settings_save(
    request: Request,
    db_s: DB,
    user: User,
    image_width: int = Form(...),
    image_scale: int = Form(2),
    theme: str = Form("default"),
    footer: str = Form(""),
    brand: str = Form(""),
    new_password: str = Form(""),
) -> Response:
    width = max(render.MIN_WIDTH, min(render.MAX_WIDTH, int(image_width)))
    scale = max(render.MIN_SCALE, min(render.MAX_SCALE, int(image_scale)))
    config.save(
        {
            "site": {
                "image_width": width,
                "image_scale": scale,
                "theme": themes.resolve(theme),
                "footer": footer,
                "brand": brand.strip(),
            }
        }
    )

    if new_password.strip():
        if len(new_password) < 6:
            return render_tpl(
                "admin_settings.html",
                request=request,
                title="设置",
                active="settings",
                width=width,
                scale=scale,
                theme=themes.resolve(theme),
                theme_choices=themes.choices(),
                footer=footer,
                brand=brand,
                saved=False,
                error="新密码至少 6 位。",
                base_url=str(request.base_url).rstrip("/"),
                status_code=400,
            )
        row = db_s.scalar(select(AdminUser).limit(1))
        if row:
            row.password_hash = security.hash_password(new_password)
            db_s.flush()

    # 渲染缓存里可能留着旧宽度/旧文末的结果，直接清掉
    render._cache.clear()
    return RedirectResponse("/admin/settings?saved=1", status_code=302)


# ---------- 名称同步 ----------
@router.post("/admin/api/sync-titles")
async def sync_titles(request: Request, db_s: DB, user: User, force: int = Query(0)) -> JSONResponse:
    """force=0 只更新超过 30 分钟没刷过的；force=1 无条件全刷。"""
    docs = db_s.scalars(select(Document).order_by(Document.action_id)).all()
    if not docs:
        return JSONResponse({"ok": True, "updated": 0, "skipped": 0, "failed": [], "checked": 0})

    cutoff = datetime.now() - timedelta(seconds=qkapi.TITLE_TTL_SECONDS)
    if force:
        targets = docs
    else:
        targets = [
            d for d in docs if d.title is None or d.title_fetched_at is None or d.title_fetched_at < cutoff
        ]

    skipped = len(docs) - len(targets)
    if not targets:
        return JSONResponse({"ok": True, "updated": 0, "skipped": skipped, "failed": [], "checked": len(docs)})

    results = await qkapi.fetch_titles([d.action_id for d in targets])
    by_id = {d.action_id: d for d in targets}
    now = datetime.now()
    updated = 0
    failed: list[dict] = []
    for res in results:
        doc = by_id.get(res.action_id)
        if doc is None:
            continue
        doc.title_fetched_at = now
        if res.title:
            doc.title = res.title[:255]
            updated += 1
        else:
            failed.append({"action_id": res.action_id, "reason": res.error or "接口未返回 title"})
    db_s.flush()
    return JSONResponse(
        {"ok": True, "updated": updated, "skipped": skipped, "failed": failed, "checked": len(targets)}
    )


@router.get("/admin/api/doc/{action_id}")
def api_doc(db_s: DB, user: User, action_id: str) -> JSONResponse:
    doc = db_s.get(Document, action_id)
    return JSONResponse(
        {
            "action_id": action_id,
            "content": doc.content if doc else "",
            "title": doc.title if doc else None,
            "exists": doc is not None,
        }
    )


# ---------- 预览 ----------
@router.get("/admin/thumb/{action_id}", include_in_schema=False)
def thumb(request: Request, db_s: DB, user: User, action_id: str) -> Response:
    """列表里的缩略预览：和公开链接同一套渲染，但不吃客户端缓存。"""
    doc = db_s.get(Document, action_id)
    content = doc.content if doc is not None else ""
    # 样式统一跟随全局设置
    theme_name = _default_theme()
    return Response(
        content=render.render_markdown(
            action_id,
            content,
            _width(),
            _footer(),
            scale_factor=_scale(),
            theme=themes.get(theme_name),
            theme_name=theme_name,
        ),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


def _render_preview(content: str) -> bytes:
    """预览固定用全局样式，和最终出图保持一致。"""
    name = _default_theme()
    return render.render_markdown(
        "__preview__",
        content,
        _width(),
        _footer(),
        scale_factor=_scale(),
        theme=themes.get(name),
        theme_name=name,
    )


@router.post("/admin/preview")
def preview(request: Request, user: User, content: str = Form("")) -> Response:
    return _png(_render_preview(content))


@router.post("/admin/preview-body")
def preview_body(
    request: Request,
    user: User,
    content: Annotated[str, Body(embed=True)] = "",
) -> Response:
    """给编辑器实时预览用（JSON 请求体）。"""
    return _png(_render_preview(content))


def _png(data: bytes) -> Response:
    return Response(
        content=data,
        media_type="image/png",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
