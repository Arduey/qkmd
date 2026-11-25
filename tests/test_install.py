"""安装向导的端到端测试（用 SQLite 代替 MySQL，走同一套安装流程）。"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """每个测试用全新的实例目录，避免相互污染。"""
    monkeypatch.setenv("QKMD_TEST", "1")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

    from app import config

    instance = tmp_path / "instance"
    monkeypatch.setattr(config, "INSTANCE_DIR", instance)
    monkeypatch.setattr(config, "CONFIG_PATH", instance / "config.json")
    monkeypatch.setattr(config, "CACHE_DIR", instance / "cache")
    config.reload()

    from app import db

    db.reset_engine()
    yield config
    db.reset_engine()
    config.reload()
    config.CONFIG_PATH.unlink(missing_ok=True)


def _use_sqlite(config) -> None:
    config.save(
        {
            "db": {
                "driver": "sqlite",
                "host": "",
                "port": 0,
                "user": "",
                "password": "",
                "name": str(config.INSTANCE_DIR / "test.db"),
            }
        }
    )
    from app import db

    db.reset_engine()


def test_fresh_site_redirects_to_install(env):
    from app.main import app

    client = TestClient(app)
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/install"

    page = client.get("/install")
    assert page.status_code == 200
    assert "安装向导" in page.text


def test_admin_requires_login(env):
    """装好之后：未登录访问后台要跳登录页。"""
    config = env
    _use_sqlite(config)

    from app import db
    from app.main import app

    db.create_all()
    # 直接写配置标成已安装（不走向导，只为拿掉 /install 的重定向）
    from app import security
    from app.models import AdminUser

    with db.session() as s:
        s.add(AdminUser(username="admin", password_hash=security.hash_password("secret123")))
    config.save({"installed": True, "admin": {"username": "admin"}})

    client = TestClient(app)
    resp = client.get("/admin", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/login"

    # 登录后才能进
    ok = client.post(
        "/login", data={"username": "admin", "password": "secret123"}, follow_redirects=False
    )
    assert ok.status_code == 302
    assert ok.headers["location"] == "/admin"
    assert client.get("/admin").status_code == 200

    # 密码错不给进
    bad = TestClient(app).post("/login", data={"username": "admin", "password": "wrong"})
    assert bad.status_code == 400


def test_full_install_flow(env):
    """走完两步向导：建库建表 → 管理员 → 自动登录 → 能进后台。"""
    config = env
    _use_sqlite(config)

    from app.main import app
    from app import db
    from app.models import AdminUser

    db.create_all()
    with db.session() as s:
        assert s.query(AdminUser).count() == 0

    client = TestClient(app)
    # 第 2 步：管理员 + 出图设置
    resp = client.post(
        "/install/finish",
        data={
            "username": "admin",
            "user_password": "secret123",
            "image_width": "760",
            "footer": "**文末**固定内容",
            "brand": "乐乐授权文档",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == "/admin"
    assert config.load()["installed"] is True
    assert config.load()["site"]["image_width"] == 760

    with db.session() as s:
        row = s.query(AdminUser).one()
        assert row.username == "admin"

    # 安装完成后自动带上了会话
    admin = client.get("/admin")
    assert admin.status_code == 200
    assert "全部文档" in admin.text


def test_install_rejects_bad_input(env):
    config = env
    _use_sqlite(config)

    from app.main import app

    client = TestClient(app)
    resp = client.post(
        "/install/finish",
        data={"username": "admin", "user_password": "123", "image_width": "900", "footer": "", "brand": ""},
    )
    assert resp.status_code == 400
    assert "至少 6 位" in resp.text
    assert config.load()["installed"] is False

    resp = client.post(
        "/install/finish",
        data={"username": "admin", "user_password": "secret123", "image_width": "10", "footer": "", "brand": ""},
    )
    assert resp.status_code == 400
    assert "360" in resp.text


def test_install_only_once(env):
    config = env
    _use_sqlite(config)

    from app.main import app, db

    db.create_all()
    client = TestClient(app)
    client.post(
        "/install/finish",
        data={"username": "admin", "user_password": "secret123", "image_width": "900", "footer": "", "brand": ""},
        follow_redirects=False,
    )
    again = client.get("/install", follow_redirects=False)
    assert again.status_code == 302
    assert again.headers["location"] == "/admin"
