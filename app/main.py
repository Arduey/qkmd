"""应用入口：把路由装配起来。"""
from __future__ import annotations

import sys
from contextlib import asynccontextmanager

# 先做环境自检，再导入会用 sqlalchemy 等第三方库的模块。
# Python 3.13+ 配旧版 SQLAlchemy 时，import 阶段就会抛 AssertionError，
# 那样看不到「该升级哪个包」的提示，所以这个导入必须排在最前面。
from . import preflight

try:
    _warnings = preflight.run_all()
except RuntimeError as exc:
    print(f"\n[启动失败] {exc}\n", file=sys.stderr)
    raise SystemExit(1) from exc

for _w in _warnings:
    print(f"[环境提示] {_w}", file=sys.stderr)
del _warnings

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import HTMLResponse, RedirectResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from starlette.exceptions import HTTPException as NotFound  # noqa: E402

from . import config, db  # noqa: E402
from .errors import NeedLogin  # noqa: E402
from .routes import admin, install, public  # noqa: E402
from .templating import render  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    if config.is_installed():
        try:
            db.reset_engine()
            db.create_all()
        except Exception:
            # 装好了但数据库暂时连不上时不要让进程起不来
            pass
    yield


app = FastAPI(title="Quicker 文档图床", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(config.BASE_DIR / "app" / "static")), name="static")

app.include_router(install.router)
app.include_router(admin.router)
app.include_router(public.router)


@app.get("/healthz", include_in_schema=False)
async def healthz() -> Response:
    return Response("ok", media_type="text/plain")


@app.exception_handler(NotFound)
def not_found(request: Request, exc) -> Response:
    if request.url.path.startswith(("/admin", "/install", "/static", "/healthz")):
        return HTMLResponse(
            render("not_found.html", request=request, title="页面不存在"), status_code=404
        )
    # 公开链接一律当作文档名：不存在也返回占位图
    from .routes.public import placeholder_image

    return Response(
        content=placeholder_image(),
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@app.exception_handler(NeedLogin)
async def need_login(request: Request, exc: NeedLogin) -> Response:
    target = "/login"
    if not config.is_installed():
        target = "/install"
    return RedirectResponse(target, status_code=302)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    target = "/admin" if config.is_installed() else "/install"
    return RedirectResponse(target, status_code=302)
