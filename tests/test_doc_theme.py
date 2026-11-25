"""单篇主题覆盖、全局默认主题、以及旧库加列的迁移。"""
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
            "site": {
                "image_width": 600,
                "image_scale": 2,
                "theme": "default",
                "footer": "",
                "brand": "",
            },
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


def _corner(client, action_id=UUID):
    """取图片右下角像素，用来判断背景色。"""
    png = client.get(f"/{action_id}").content
    img = Image.open(io.BytesIO(png)).convert("RGB")
    return img.getpixel((img.width - 5, img.height - 5))


def test_global_theme_applies(client):
    client.post("/admin/save", data={"action_id": UUID, "content": "内容", "theme": ""})
    # 默认白底
    assert _corner(client)[0] > 250

    client.post(
        "/admin/settings",
        data={
            "image_width": "600",
            "image_scale": "2",
            "theme": "dark",
            "footer": "",
            "brand": "",
            "new_password": "",
        },
    )
    dark = _corner(client)
    assert sum(dark) < 120, f"切到 dark 主题后背景应变深，实测 {dark}"


def test_document_theme_no_longer_overrides_global(client):
    """单篇样式已取消：即使请求里带了 theme，也一律跟随后台全局设置。"""
    client.post(
        "/admin/settings",
        data={
            "image_width": "600",
            "image_scale": "2",
            "theme": "default",
            "footer": "",
            "brand": "",
            "new_password": "",
        },
    )
    # 故意带上单篇 theme=dark，应被忽略
    client.post("/admin/save", data={"action_id": UUID, "content": "内容", "theme": "dark"})

    corner = _corner(client)
    assert corner[0] > 250, f"应仍为全局的浅色，实测 {corner}"


def test_edit_page_has_no_theme_selector(client):
    """编辑页不再提供单篇样式下拉，改为提示跟随后台设置。"""
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    html = client.get(f"/admin/edit/{UUID}").text
    assert 'name="theme"' not in html
    assert "卡片样式跟随后台" in html


def test_settings_page_shows_theme_choices(client):
    html = client.get("/admin/settings").text
    assert "默认卡片样式" in html
    for tid in ("default", "paper", "dark", "magazine", "mint", "mono"):
        assert f'value="{tid}"' in html


def test_changing_global_theme_invalidates_etag(client):
    """改全局主题后 ETag 必须变，否则客户端一直用旧图。"""
    client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    etag1 = client.get(f"/{UUID}").headers["etag"]

    client.post(
        "/admin/settings",
        data={
            "image_width": "600",
            "image_scale": "2",
            "theme": "magazine",
            "footer": "",
            "brand": "",
            "new_password": "",
        },
    )
    etag2 = client.get(f"/{UUID}").headers["etag"]
    assert etag1 != etag2


def test_invalid_theme_value_is_sanitised(client):
    """乱填的主题名要被规整成默认，不能把渲染搞崩。"""
    client.post("/admin/save", data={"action_id": UUID, "content": "内容", "theme": "'; DROP TABLE--"})
    r = client.get(f"/{UUID}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


def test_preview_uses_global_theme(client):
    """预览必须跟全局样式一致，不能有自己的样式参数。"""
    client.post(
        "/admin/settings",
        data={
            "image_width": "600",
            "image_scale": "2",
            "theme": "dark",
            "footer": "",
            "brand": "",
            "new_password": "",
        },
    )
    r = client.post("/admin/preview", data={"content": "# 预览"})
    assert r.status_code == 200
    img = Image.open(io.BytesIO(r.content)).convert("RGB")
    corner = img.getpixel((img.width - 5, img.height - 5))
    assert sum(corner) < 120


def test_old_database_gets_theme_column(tmp_path, monkeypatch):
    """模拟旧库（documents 表没有 theme 列），启动后应自动补上。"""
    from sqlalchemy import create_engine, inspect, text

    from app import config, db

    instance = tmp_path / "old"
    db_file = instance / "old.db"
    instance.mkdir(parents=True, exist_ok=True)

    # 手工建一个「旧版」库：documents 缺 theme 列
    raw = create_engine(f"sqlite+pysqlite:///{db_file}", future=True)
    with raw.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE documents ("
                "action_id VARCHAR(64) PRIMARY KEY, content TEXT, "
                "title VARCHAR(255), title_fetched_at DATETIME, "
                "created_at DATETIME, updated_at DATETIME)"
            )
        )
        conn.execute(text("INSERT INTO documents (action_id, content) VALUES ('old1', '# 旧数据')"))
    raw.dispose()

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
                "name": str(db_file),
            },
            "site": {"image_width": 600, "image_scale": 1, "theme": "default"},
            "installed": True,
        }
    )
    db.reset_engine()
    db.create_all()

    insp = inspect(db.engine())
    cols = {c["name"] for c in insp.get_columns("documents")}
    assert "theme" in cols, "旧库应被自动补上 theme 列"

    # 旧数据仍然可读
    with db.session() as s:
        rows = s.execute(text("SELECT action_id, theme FROM documents")).fetchall()
    assert rows and rows[0][0] == "old1"

    db.reset_engine()
    config.reload()