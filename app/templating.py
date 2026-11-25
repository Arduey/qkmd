"""极简模板渲染：Jinja2 + 统一的上下文（当前用户、站点设置）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import config, security

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def current_user(request: Request) -> str | None:
    return security.read_session(request.cookies.get(security.COOKIE_NAME))


def render(template: str, *, request: Request, status_code: int = 200, **ctx: Any) -> HTMLResponse:
    site = config.load().get("site", {})
    base = {
        "request": request,
        "user": current_user(request),
        "site": site,
        "installed": config.is_installed(),
        "version": "1.0.0",
    }
    base.update(ctx)
    html = env.get_template(template).render(**base)
    return HTMLResponse(html, status_code=status_code)
