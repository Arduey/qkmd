"""安装向导：不手工改文件、不跑命令，全部在网页里填完。"""
from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response

from .. import config, db, security
from ..models import AdminUser
from ..templating import render

router = APIRouter()


def _guard() -> None:
    """已安装就跳走，安装向导只走一次。"""
    if config.is_installed():
        raise _Redirect("/admin")


class _Redirect(Exception):
    def __init__(self, to: str) -> None:
        self.to = to


@router.get("/install", include_in_schema=False)
async def install_page(request: Request) -> Response:
    if config.is_installed():
        return RedirectResponse("/admin", status_code=302)
    return render("install.html", request=request, title="安装向导", step=1, error=None, form={})


@router.post("/install", include_in_schema=False)
async def install_submit(
    request: Request,
    host: str = Form("127.0.0.1"),
    port: int = Form(3306),
    user: str = Form(...),
    password: str = Form(""),
    name: str = Form("qkmd"),
) -> Response:
    if config.is_installed():
        return RedirectResponse("/admin", status_code=302)

    form = {"host": host, "port": port, "user": user, "name": name}

    def fail(message: str, step: int = 1) -> Response:
        return render("install.html", request=request, title="安装向导", step=step, error=message, form=form, status_code=400)

    if not name.replace("_", "").isalnum():
        return fail("数据库名只能包含字母、数字、下划线。")
    if not 1 <= int(port) <= 65535:
        return fail("端口需在 1–65535 之间。")

    # 先落盘连接信息（root 权限可能建库失败，仍需保留以便用户修正）
    config.save(
        {
            "db": {
                "driver": "mysql",
                "host": host,
                "port": int(port),
                "user": user,
                "password": password,
                "name": name,
            }
        }
    )
    db.reset_engine()

    ok, message = db.ensure_database()
    if not ok:
        return fail(f"数据库连接或建库失败：{message}")
    ok, message = db.ping()
    if not ok:
        return fail(f"数据库连接失败：{message}")

    try:
        db.create_all()
    except Exception as exc:  # pragma: no cover - 依赖具体数据库
        return fail(f"建表失败：{exc}")

    config.save({"db_pending": False})
    return render(
        "install.html",
        request=request,
        title="安装向导",
        step=2,
        error=None,
        form=form,
    )


@router.post("/install/finish", include_in_schema=False)
async def install_finish(
    request: Request,
    username: str = Form(...),
    user_password: str = Form(...),
    image_width: int = Form(900),
    footer: str = Form(""),
    brand: str = Form(""),
) -> Response:
    if config.is_installed():
        return RedirectResponse("/admin", status_code=302)

    username = username.strip()
    if not username:
        return render("install.html", request=request, title="安装向导", step=2, error="管理员账号不能为空。", form={}, status_code=400)
    if len(user_password) < 6:
        return render("install.html", request=request, title="安装向导", step=2, error="密码至少 6 位。", form={}, status_code=400)
    if not 360 <= int(image_width) <= 2400:
        return render("install.html", request=request, title="安装向导", step=2, error="图片宽度需在 360–2400 之间。", form={}, status_code=400)

    config.save(
        {
            "site": {
                "image_width": int(image_width),
                "footer": footer,
                "brand": brand.strip(),
            }
        }
    )

    try:
        db.reset_engine()
        db.create_all()
        from sqlalchemy import delete

        with db.session() as s:
            s.execute(delete(AdminUser))
            s.add(AdminUser(username=username, password_hash=security.hash_password(user_password)))
    except Exception as exc:  # pragma: no cover
        return render("install.html", request=request, title="安装向导", step=2, error=f"写入管理员失败：{exc}", form={}, status_code=400)

    config.save(
        {
            "installed": True,
            "admin": {"username": username},
        }
    )
    db.reset_engine()
    resp = RedirectResponse("/admin", status_code=302)
    resp.set_cookie(
        security.COOKIE_NAME,
        security.make_session(username),
        max_age=security.SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return resp
