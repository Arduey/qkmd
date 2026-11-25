"""高清倍数：从配置读取到出图的完整链路。"""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import render  # noqa: E402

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
            "site": {"image_width": 700, "image_scale": 2, "footer": "", "brand": ""},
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


def _w(client, action_id=UUID) -> int:
    png = client.get(f"/{action_id}").content
    return Image.open(io.BytesIO(png)).width


def test_settings_expose_scale(client):
    html = client.get("/admin/settings").text
    assert "高清倍数" in html
    # 当前值应被选中
    assert 'value="2" selected' in html


def test_scale_applies_to_public_image(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    assert _w(client) == 700 * 2

    client.post(
        "/admin/settings",
        data={"image_width": "700", "image_scale": "3", "footer": "", "brand": "", "new_password": ""},
    )
    assert _w(client) == 700 * 3


def test_scale_change_invalidates_etag(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    etag1 = client.get(f"/{UUID}").headers["etag"]

    client.post(
        "/admin/settings",
        data={"image_width": "700", "image_scale": "4", "footer": "", "brand": "", "new_password": ""},
    )
    etag2 = client.get(f"/{UUID}").headers["etag"]
    assert etag1 != etag2, "改倍数后 ETag 必须变，否则客户端会一直用旧图"


def test_scale_out_of_range_is_clamped(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    client.post(
        "/admin/settings",
        data={"image_width": "700", "image_scale": "99", "footer": "", "brand": "", "new_password": ""},
    )
    assert _w(client) == 700 * render.MAX_SCALE


def test_settings_page_shows_effective_size(client):
    html = client.get("/admin/settings").text
    # 700 × 2 = 1400
    assert "1400px" in html


def test_missing_scale_falls_back_to_default(client):
    """老配置没有 image_scale 字段时，也要按默认倍数出图，不能报错。"""
    from app import config

    cfg = config.load()
    cfg["site"].pop("image_scale", None)
    config.save({"site": cfg["site"]})
    # 模拟旧配置：直接写盘去掉该键
    import json

    data = json.loads(config.CONFIG_PATH.read_text("utf-8"))
    data["site"].pop("image_scale", None)
    config.CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False), "utf-8")

    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    assert _w(client) == 700 * render.DEFAULT_SCALE


def test_invalid_scale_value_falls_back(client):
    from app import config, sitesettings

    config.save({"site": {"image_scale": "abc"}})
    assert sitesettings.scale() == render.DEFAULT_SCALE


def test_install_wizard_accepts_scale(tmp_path, monkeypatch):
    """全新安装时能设置倍数。"""
    from app import config, db

    instance = tmp_path / "fresh"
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
                "name": str(instance / "f.db"),
            }
        }
    )
    db.reset_engine()
    db.create_all()

    from app.main import app

    c = TestClient(app)
    r = c.post(
        "/install/finish",
        data={
            "username": "admin",
            "user_password": "secret123",
            "image_width": "820",
            "image_scale": "3",
            "footer": "",
            "brand": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert config.load()["site"]["image_scale"] == 3
    assert config.load()["site"]["image_width"] == 820

    db.reset_engine()
    config.reload()


def test_install_wizard_rejects_bad_scale(tmp_path, monkeypatch):
    from app import config, db

    instance = tmp_path / "bad"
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
                "name": str(instance / "b.db"),
            }
        }
    )
    db.reset_engine()
    db.create_all()

    from app.main import app

    c = TestClient(app)
    r = c.post(
        "/install/finish",
        data={
            "username": "admin",
            "user_password": "secret123",
            "image_width": "900",
            "image_scale": "9",
            "footer": "",
            "brand": "",
        },
    )
    assert r.status_code == 400
    assert "1–4" in r.text or "1-4" in r.text

    db.reset_engine()
    config.reload()