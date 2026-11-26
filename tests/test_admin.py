"""后台与公开路由的集成测试（SQLite 代替 MySQL）。"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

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
            "site": {"image_width": 800, "footer": "**文末**固定内容", "brand": ""},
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


def _save(client, action_id: str, content: str):
    return client.post("/admin/save", data={"action_id": action_id, "content": content})


def test_save_and_list(client):
    r = _save(client, UUID, "# 乐乐授权\n\n正文")
    assert r.status_code == 200
    assert r.json()["ok"] is True

    page = client.get("/admin")
    assert page.status_code == 200
    assert UUID in page.text
    assert "名称未获取" in page.text  # title 还没同步
    # 列表卡片现在只保留：缩略图 + 标题 + 三个等宽按钮
    assert 'class="title' in page.text
    assert 'class="acts"' in page.text
    # 之前会挤行的两行信息已按需求移除
    assert 'class="aid"' not in page.text
    assert 'class="inline"' not in page.text


def test_list_shows_thumbnail_endpoint(client):
    _save(client, UUID, "# 标题")
    thumb = client.get(f"/admin/thumb/{UUID}")
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/png"
    assert thumb.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_save_rejects_bad_action_id(client):
    for bad in ["", "带中文", "-abc", "../etc", "a" * 80, "a b"]:
        r = _save(client, bad, "x")
        assert r.status_code == 400, bad
        assert r.json()["ok"] is False


def test_save_updates_existing(client):
    _save(client, UUID, "一")
    _save(client, UUID, "二")
    page = client.get("/admin")
    assert page.text.count(UUID) >= 1
    import re

    assert "二" in client.get("/admin/api/doc/" + UUID).json()["content"]
    assert re.search(r"共 1 篇", page.text)


def test_delete_removes_document(client):
    _save(client, UUID, "x")
    r = client.post(f"/admin/delete/{UUID}", follow_redirects=False)
    assert r.status_code == 302
    doc = client.get(f"/admin/api/doc/{UUID}").json()
    assert doc["exists"] is False


def test_preview_uses_site_width_and_footer(client):
    import io

    from PIL import Image

    r = client.post("/admin/preview", data={"content": "# 预览"})
    assert r.status_code == 200
    img = Image.open(io.BytesIO(r.content))
    # 默认高清倍数下，出图像素 = 显示宽度 × 倍数
    from app.render import DEFAULT_SCALE
    assert img.width == 800 * DEFAULT_SCALE


def test_settings_save_applies_to_new_renders(client):
    import io

    from PIL import Image

    r = client.post(
        "/admin/settings",
        data={"image_width": "640", "footer": "新的文末", "brand": "乐乐", "new_password": ""},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert "saved=1" in r.headers["location"]

    _save(client, UUID, "正文")
    img = Image.open(io.BytesIO(client.get(f"/admin/thumb/{UUID}").content))
    from app.render import DEFAULT_SCALE
    assert img.width == 640 * DEFAULT_SCALE


def test_settings_password_change(client):
    r = client.post(
        "/admin/settings",
        data={"image_width": "900", "footer": "", "brand": "", "new_password": "newpass123"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    fresh = TestClient(client.app)
    ok = fresh.post(
        "/login", data={"username": "admin", "password": "newpass123"}, follow_redirects=False
    )
    assert ok.status_code == 302
    bad = fresh.post(
        "/login", data={"username": "admin", "password": "secret123"}, follow_redirects=False
    )
    assert bad.status_code == 400


def test_settings_rejects_short_password(client):
    r = client.post(
        "/admin/settings",
        data={"image_width": "900", "footer": "", "brand": "", "new_password": "123"},
    )
    assert r.status_code == 400
    assert "至少 6 位" in r.text


def test_sync_titles_skips_recent(monkeypatch, client):
    """30 分钟内已同步过的文档默认跳过；force=1 全刷。"""
    from app import db, qkapi
    from app.models import Document

    _save(client, UUID, "x")
    with db.session() as s:
        doc = s.get(Document, UUID)
        doc.title = "乐乐授权"
        doc.title_fetched_at = datetime.now() - timedelta(minutes=5)

    calls: list[list[str]] = []

    async def fake_fetch(ids, concurrency=6):
        calls.append(list(ids))
        return [qkapi.TitleResult(i, "新名称") for i in ids]

    monkeypatch.setattr(qkapi, "fetch_titles", fake_fetch)

    r = client.post("/admin/api/sync-titles")
    assert r.status_code == 200
    assert r.json()["updated"] == 0
    assert r.json()["skipped"] == 1
    assert calls == []  # 没发请求

    r2 = client.post("/admin/api/sync-titles?force=1")
    assert r2.json()["updated"] == 1
    assert calls and calls[-1] == [UUID]


def test_sync_titles_refreshes_stale(monkeypatch, client):
    from app import db, qkapi
    from app.models import Document

    _save(client, UUID, "x")
    with db.session() as s:
        doc = s.get(Document, UUID)
        doc.title = "旧名称"
        doc.title_fetched_at = datetime.now() - timedelta(minutes=45)

    async def fake_fetch(ids, concurrency=6):
        return [qkapi.TitleResult(i, "乐乐授权") for i in ids]

    monkeypatch.setattr(qkapi, "fetch_titles", fake_fetch)
    r = client.post("/admin/api/sync-titles")
    assert r.json()["updated"] == 1

    page = client.get("/admin")
    assert "乐乐授权" in page.text


def test_sync_titles_reports_failures(monkeypatch, client):
    from app import qkapi

    _save(client, UUID, "x")

    async def fake_fetch(ids, concurrency=6):
        return [qkapi.TitleResult(i, None, "HTTP 500") for i in ids]

    monkeypatch.setattr(qkapi, "fetch_titles", fake_fetch)
    r = client.post("/admin/api/sync-titles?force=1").json()
    assert r["updated"] == 0
    assert r["failed"] and r["failed"][0]["reason"] == "HTTP 500"


def test_extract_title_shapes():
    from app.qkapi import extract_title

    assert extract_title({"data": {"title": "乐乐授权"}}) == "乐乐授权"
    assert extract_title({"title": "顶层"}) == "顶层"
    assert extract_title({"data": {"title": "  "}}) is None
    assert extract_title({"data": {}}) is None
    assert extract_title([]) is None
    assert extract_title({"data": {"title": 123}}) is None


def test_admin_pages_require_login_after_logout(client):
    client.post("/logout", follow_redirects=False)
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/login"


def test_list_title_is_single_line_ellipsis(client):
    """标题必须单行 + 省略号，不能换行撑高卡片。

    这条来自实际反馈：标题换行后看起来像图片里的文字，分不清区域。
    """
    _save(client, UUID, "内容")
    page = client.get("/admin").text

    # 模板结构
    assert 'class="title ' in page or 'class="title"' in page
    # CSS 约束（样式表由静态文件提供，这里校验规则存在）
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text(
        encoding="utf-8"
    )
    block = css.split(".doc .title {", 1)[1].split("}", 1)[0]
    assert "white-space: nowrap" in block, "标题必须禁止换行"
    assert "text-overflow: ellipsis" in block, "标题超出必须省略号"
    assert "overflow: hidden" in block
    # 不能再有 -webkit-line-clamp（那是多行截断）
    assert "line-clamp" not in block


def test_list_buttons_share_equal_width():
    """三个操作按钮要用同一套 flex 规则等分，不能被 form 打断。"""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text(
        encoding="utf-8"
    )
    assert ".doc .acts > form > button.btn" in css
    assert "flex: 1 1 0" in css
    assert "display:contents" in (
        Path(__file__).resolve().parent.parent / "app" / "templates" / "admin_list.html"
    ).read_text(encoding="utf-8")


def test_list_meta_is_visually_separated():
    """信息区要和图片区有明显区分（不同底色 + 上边线）。"""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text(
        encoding="utf-8"
    )
    thumb = css.split(".doc .thumb {", 1)[1].split("}", 1)[0]
    meta = css.split(".doc .meta {", 1)[1].split("}", 1)[0]
    assert "background" in thumb
    assert "background" in meta
    assert "border-top" in meta
    # 两块底色必须不同，否则看不出分界
    assert "241, 243, 246" in thumb or "#f1f3f6" in thumb


# ---------- 动作 id 改名 ----------

def test_rename_document(client):
    """改名：旧 id 消失、新 id 可用，内容与名称都保留。"""
    from app import db
    from app.models import Document
    from datetime import datetime

    old, new = UUID, "f47ac10b-58cc-4372-a567-0e02b2c3d479"
    _save(client, old, "# 原标题内容")
    # 给个名称，验证改名不丢
    with db.session() as s:
        d = s.get(Document, old)
        d.title = "乐乐授权"
        d.title_fetched_at = datetime.now()

    r = client.post(
        "/admin/save",
        data={"action_id": new, "content": "# 改名后内容", "original_id": old},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["renamed"] is True
    assert data["action_id"] == new

    with db.session() as s:
        assert s.get(Document, old) is None, "旧记录应被删除"
        moved = s.get(Document, new)
        assert moved is not None
        assert "改名后内容" in moved.content
        assert moved.title == "乐乐授权", "改名不应丢掉动作名称"


def test_rename_to_existing_id_is_rejected(client):
    """改成一个已存在的 id 要被拒绝，不能覆盖别人的文档。"""
    a, b = UUID, "f47ac10b-58cc-4372-a567-0e02b2c3d479"
    _save(client, a, "A 的内容")
    _save(client, b, "B 的内容")

    r = client.post("/admin/save", data={"action_id": b, "content": "想覆盖", "original_id": a})
    assert r.status_code == 400
    assert "已经存在" in r.json()["error"]

    # 两边内容都不能被改动
    assert "A 的内容" in client.get(f"/admin/api/doc/{a}").json()["content"]
    assert "B 的内容" in client.get(f"/admin/api/doc/{b}").json()["content"]


def test_rename_to_reserved_name_is_rejected(client):
    _save(client, UUID, "内容")
    for bad in ("admin", "login", "install", "static", "api"):
        r = client.post("/admin/save", data={"action_id": bad, "content": "x", "original_id": UUID})
        assert r.status_code == 400, bad
        assert "保留" in r.json()["error"]


def test_rename_validates_new_id_format(client):
    _save(client, UUID, "内容")
    for bad in ("带中文", "-abc", "a b", ""):
        r = client.post("/admin/save", data={"action_id": bad, "content": "x", "original_id": UUID})
        assert r.status_code == 400, bad


def test_save_without_original_id_still_works(client):
    """不传 original_id 时就是普通保存（新建/更新），不触发改名。"""
    r = client.post("/admin/save", data={"action_id": UUID, "content": "内容"})
    assert r.status_code == 200
    assert r.json()["renamed"] is False

    r2 = client.post("/admin/save", data={"action_id": UUID, "content": "内容2"})
    assert r2.status_code == 200
    assert r2.json()["renamed"] is False
    assert "内容2" in client.get(f"/admin/api/doc/{UUID}").json()["content"]


def test_same_id_with_original_is_not_rename(client):
    """original_id 与 action_id 相同：视为普通保存。"""
    _save(client, UUID, "内容")
    r = client.post(
        "/admin/save", data={"action_id": UUID, "content": "内容改", "original_id": UUID}
    )
    assert r.json()["renamed"] is False
    assert "内容改" in client.get(f"/admin/api/doc/{UUID}").json()["content"]


def test_renamed_document_serves_image_at_new_path(client):
    """改名后新链接能出图，旧链接变成占位图。"""
    old, new = UUID, "f47ac10b-58cc-4372-a567-0e02b2c3d479"
    _save(client, old, "# 内容")
    client.post("/admin/save", data={"action_id": new, "content": "# 内容", "original_id": old})

    assert client.get(f"/{new}").status_code == 200
    # 旧 id 仍返回图片（占位），符合「不存在也返回占位图」的设计
    assert client.get(f"/{old}").status_code == 200
    body_new = client.get(f"/{new}").content
    body_old = client.get(f"/{old}").content
    assert body_new != body_old, "新旧地址内容应不同（旧的是占位图）"


def test_edit_page_id_is_editable(client):
    """编辑页的动作 id 输入框不能再是 readonly。"""
    _save(client, UUID, "内容")
    html = client.get(f"/admin/edit/{UUID}").text
    assert 'id="action_id"' in html
    assert "readonly" not in html.split('id="action_id"')[1].split(">")[0]
    # 需要 original_id 隐藏字段来支持改名
    assert 'name="original_id"' in html


def test_id_row_layout_alignment():
    """动作 id 行对齐：hint 必须在 flex 行之外。

    否则 align-items:flex-end 对齐的是含 hint 的整个 field 底部，
    按钮会掉到 hint 下方（实测错位 45px）。
    """
    from pathlib import Path

    tpl = (
        Path(__file__).resolve().parent.parent / "app" / "templates" / "admin_edit.html"
    ).read_text(encoding="utf-8")
    row = tpl.split('class="idrow"', 1)[1].split("</div>\n    <div class=\"hint\"", 1)[0]
    assert 'class="hint"' not in row, "hint 不能放在 .idrow 里面"

    css = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text(
        encoding="utf-8"
    )
    block = css.split(".idrow {", 1)[1].split("}", 1)[0]
    assert "align-items: flex-end" in block
    assert "gap" in block


def test_edit_page_no_per_document_theme():
    """编辑页不再有单篇样式下拉，改为提示跟随后台设置。"""
    from pathlib import Path

    tpl = (
        Path(__file__).resolve().parent.parent / "app" / "templates" / "admin_edit.html"
    ).read_text(encoding="utf-8")
    assert 'name="theme"' not in tpl
    assert "卡片样式跟随后台" in tpl


def test_list_preview_is_square_and_compact():
    """列表卡片：预览区必须是正方形，且整体要紧凑。

    之前缩略图固定 height:340px，卡片又高又大。
    """
    from pathlib import Path

    css = (
        Path(__file__).resolve().parent.parent / "app" / "static" / "app.css"
    ).read_text(encoding="utf-8")

    thumb = css.split(".doc .thumb {", 1)[1].split("}", 1)[0]
    assert "aspect-ratio: 1 / 1" in thumb, "预览区应为正方形"
    assert "height: 340px" not in thumb, "不应再固定高度"

    # 缩略图要「放大填满」预览区：cover 让短图撑满高度、长图从顶部裁切
    img = css.split(".doc .thumb img {", 1)[1].split("}", 1)[0]
    assert "object-fit: cover" in img, "缩略图应填满预览区（cover），不能留白"
    assert "object-position: top center" in img, "应从顶部开始取，保住文档标题"
    assert "width: 100%" in img and "height: 100%" in img, "图片应铺满预览区"

    # 卡片密度：最小列宽要明显小于原来的 270px
    grid = css.split(".docgrid {", 1)[1].split("}", 1)[0]
    import re

    m = re.search(r"minmax\((\d+)px", grid)
    assert m, "应使用 minmax 控制卡片宽度"
    assert int(m.group(1)) <= 220, f"卡片最小宽度仍偏大：{m.group(1)}px"
