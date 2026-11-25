"""公开链接：域名/动作id 返回渲染好的 PNG。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

UUID = "0e21e127-769b-45a1-8237-478fce2fc838"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from app import config, db, security
    from app.models import AdminUser

    instance = tmp_path / "instance"
    monkeypatch.setattr(config, "INSTANCE_DIR", instance)
    monkeypatch.setattr(config, "CONFIG_PATH", instance / "config.json")
    monkeypatch.setattr(config, "CACHE_DIR", instance / "cache")
    config.reload()
    config.save(
        {
            "db": {
                "driver": "sqlite",
                "host": "",
                "port": 0,
                "user": "",
                "password": "",
                "name": str(instance / "t.db"),
            },
            "site": {"image_width": 720, "footer": "文末固定内容", "brand": ""},
            "installed": True,
            "admin": {"username": "admin"},
        }
    )
    db.reset_engine()
    db.create_all()
    with db.session() as s:
        s.add(AdminUser(username="admin", password_hash=security.hash_password("secret123")))

    from app.main import app

    c = TestClient(app)
    c.post("/login", data={"username": "admin", "password": "secret123"})
    yield c
    db.reset_engine()
    config.reload()


def test_returns_png_at_plain_path(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "# 乐乐授权\n\n说明"})
    r = client.get(f"/{UUID}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    img = Image.open(io.BytesIO(r.content))
    from app.render import DEFAULT_SCALE
    assert img.width == 720 * DEFAULT_SCALE
    assert img.height > 100


def test_missing_document_returns_placeholder_image(client):
    """文档不存在时也要返回图片，而不是 404。"""
    r = client.get("/f47ac10b-58cc-4372-a567-0e02b2c3d479")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    img = Image.open(io.BytesIO(r.content))
    from app.render import DEFAULT_SCALE
    assert img.width == 720 * DEFAULT_SCALE


def test_empty_content_returns_placeholder_image(client):
    client.post("/admin/save", data={"action_id": UUID, "content": ""})
    r = client.get(f"/{UUID}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


def test_placeholder_and_empty_document_render_identically(client):
    """空内容文档与不存在文档应完全一致（都是「内容暂未创建」+文末）。"""
    client.post("/admin/save", data={"action_id": UUID, "content": "   \n  "})
    empty_doc = client.get(f"/{UUID}").content
    missing = client.get("/f47ac10b-58cc-4372-a567-0e02b2c3d479").content
    assert empty_doc == missing


def test_reserved_paths_do_not_500(client):
    for path in ["/admin", "/login", "/install", "/healthz"]:
        r = client.get(path, follow_redirects=False)
        assert r.status_code in (200, 302, 307), path


def test_invalid_name_returns_placeholder(client):
    r = client.get("/%E5%B8%A6%E4%B8%AD%E6%96%87")  # 带中文
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


def test_etag_304_on_repeat(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "# 缓存"})
    first = client.get(f"/{UUID}")
    etag = first.headers["etag"]
    again = client.get(f"/{UUID}", headers={"If-None-Match": etag})
    assert again.status_code == 304


def test_content_change_invalidates_etag(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "第一版"})
    etag1 = client.get(f"/{UUID}").headers["etag"]
    client.post("/admin/save", data={"action_id": UUID, "content": "第二版"})
    etag2 = client.get(f"/{UUID}").headers["etag"]
    assert etag1 != etag2


def test_width_setting_applies_to_public_image(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    client.post(
        "/admin/settings",
        data={"image_width": "480", "footer": "", "brand": "", "new_password": ""},
    )
    img = Image.open(io.BytesIO(client.get(f"/{UUID}").content))
    from app.render import DEFAULT_SCALE
    assert img.width == 480 * DEFAULT_SCALE


def test_public_link_works_without_login(tmp_path, monkeypatch):
    """关键：拿到链接的人不需要登录就能看图。"""
    from app import config, db, security
    from app.models import AdminUser

    instance = tmp_path / "i2"
    monkeypatch.setattr(config, "INSTANCE_DIR", instance)
    monkeypatch.setattr(config, "CONFIG_PATH", instance / "config.json")
    monkeypatch.setattr(config, "CACHE_DIR", instance / "cache")
    config.reload()
    config.save(
        {
            "db": {
                "driver": "sqlite",
                "host": "",
                "port": 0,
                "user": "",
                "password": "",
                "name": str(instance / "t.db"),
            },
            "site": {"image_width": 900, "footer": "", "brand": ""},
            "installed": True,
            "admin": {"username": "admin"},
        }
    )
    db.reset_engine()
    db.create_all()
    with db.session() as s:
        s.add(AdminUser(username="admin", password_hash=security.hash_password("secret123")))

    from app.main import app

    authed = TestClient(app)
    authed.post("/login", data={"username": "admin", "password": "secret123"})
    authed.post("/admin/save", data={"action_id": UUID, "content": "# 公开"})

    anon = TestClient(app)
    r = anon.get(f"/{UUID}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"

    db.reset_engine()
    config.reload()
