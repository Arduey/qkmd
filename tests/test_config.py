"""配置文件的多进程行为测试。

背景：宝塔/gunicorn 默认多 worker，安装向导只在其中一个进程里写盘。
如果配置缓存不随文件变化失效，其它 worker 会一直以为站点未安装，
表现为「装完了打开还是 /install」「改了宽度不生效」。这些测试锁住该行为。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    from app import config

    inst = tmp_path / "instance"
    monkeypatch.setattr(config, "INSTANCE_DIR", inst)
    monkeypatch.setattr(config, "CONFIG_PATH", inst / "config.json")
    monkeypatch.setattr(config, "CACHE_DIR", inst / "cache")
    config.reload()
    yield config
    config.reload()


def _write_other_process(config, payload: dict) -> None:
    """模拟另一个 worker 进程直接写盘（不经过本进程的 save）。"""
    config.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    config.CONFIG_PATH.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
    # 保证 mtime 一定有变化（部分文件系统时间粒度较粗）
    time.sleep(0.01)


def test_other_process_install_is_visible(cfg):
    """A 进程跑完安装，B 进程必须立刻看到 installed=True。"""
    assert cfg.is_installed() is False

    _write_other_process(cfg, {"installed": True, "site": {"image_width": 777}})

    assert cfg.is_installed() is True
    assert cfg.load()["site"]["image_width"] == 777


def test_other_process_setting_change_is_visible(cfg):
    """宽度改过一次后，B 进程再读要拿到新值，而不是启动时的旧值。"""
    cfg.save({"site": {"image_width": 900, "footer": "旧文末"}})
    assert cfg.load()["site"]["image_width"] == 900

    _write_other_process(
        cfg, {"installed": True, "site": {"image_width": 1200, "footer": "新文末"}}
    )

    site = cfg.load()["site"]
    assert site["image_width"] == 1200
    assert site["footer"] == "新文末"


def test_cache_still_used_when_file_unchanged(cfg):
    """文件没动时要复用缓存，不能每次请求都读盘。"""
    cfg.save({"site": {"image_width": 640}})
    first = cfg.load()
    second = cfg.load()
    assert first is second


def test_deleted_config_falls_back_to_defaults(cfg):
    """配置文件被删掉（重装场景）要回到未安装状态。"""
    cfg.save({"installed": True, "site": {"image_width": 500}})
    assert cfg.is_installed() is True

    cfg.CONFIG_PATH.unlink()
    assert cfg.is_installed() is False
    assert cfg.load()["site"]["image_width"] == 900


def test_corrupt_config_does_not_crash(cfg):
    """写入过程中被打断导致 JSON 损坏时，不能抛异常把请求打挂。"""
    cfg.INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    cfg.CONFIG_PATH.write_text("{ 这不是合法 JSON", "utf-8")
    cfg.reload()

    assert cfg.is_installed() is False
    assert cfg.load()["site"]["image_width"] == 900


def test_save_updates_cache_and_stamp(cfg):
    """save 之后紧接着 load 应该是同一份缓存对象，且能读回写入内容。"""
    saved = cfg.save({"site": {"image_width": 1234}})
    loaded = cfg.load()
    assert loaded is saved
    assert loaded["site"]["image_width"] == 1234


def test_revision_changes_after_write(cfg):
    """revision() 供渲染层判断配置是否换过。"""
    cfg.save({"site": {"image_width": 800}})
    before = cfg.revision()
    assert before is not None

    _write_other_process(cfg, {"site": {"image_width": 801}})
    after = cfg.revision()
    assert after != before
