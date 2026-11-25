"""全局配置：实例配置落盘在 instance/config.json，由安装向导写入。"""
from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"
CONFIG_PATH = INSTANCE_DIR / "config.json"
CACHE_DIR = INSTANCE_DIR / "cache"
FONT_DIR = BASE_DIR / "assets" / "fonts"

_lock = threading.RLock()
_cache: dict[str, Any] | None = None
# 缓存对应的文件指纹 (mtime_ns, size)；多 worker / 多进程部署下靠它感知别的进程写盘
_cache_stamp: tuple[int, int] | None = None

DEFAULTS: dict[str, Any] = {
    "installed": False,
    "secret_key": "",
    "db": {
        "driver": "mysql",
        "host": "127.0.0.1",
        "port": 3306,
        "user": "",
        "password": "",
        "name": "qkmd",
    },
    "admin": {"username": "", "password_hash": ""},
    "site": {
        "image_width": 900,
        # 高清倍数：1 最省流量但放大看会糊，2 是清晰度与体积的默认平衡点
        "image_scale": 2,
        "footer": "",
        "brand": "",
    },
}


def _merge(base: dict, patch: dict) -> dict:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def ensure_dirs() -> None:
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _stamp() -> tuple[int, int] | None:
    """配置文件的 (mtime_ns, size)。文件不存在返回 None。"""
    try:
        st = CONFIG_PATH.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def load() -> dict[str, Any]:
    global _cache, _cache_stamp
    with _lock:
        stamp = _stamp()
        # 指纹没变才复用缓存：gunicorn 多 worker 时，安装向导在 A 进程写盘，
        # B 进程必须靠 mtime 变化重新读取，否则会一直以为「未安装」。
        if _cache is not None and stamp == _cache_stamp:
            return _cache
        data = dict(DEFAULTS)
        if stamp is not None:
            try:
                data = _merge(DEFAULTS, json.loads(CONFIG_PATH.read_text("utf-8")))
            except Exception:
                data = dict(DEFAULTS)
        if not data.get("secret_key"):
            data["secret_key"] = secrets.token_hex(32)
        _cache = data
        _cache_stamp = stamp
        return data


def revision() -> tuple[int, int] | None:
    """当前配置的指纹，供其它模块判断「配置是否换过」。"""
    return _stamp()


def save(patch: dict[str, Any]) -> dict[str, Any]:
    """把 patch 深合并进配置并落盘。"""
    global _cache, _cache_stamp
    with _lock:
        data = _merge(load(), patch)
        ensure_dirs()
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(CONFIG_PATH)
        try:
            CONFIG_PATH.chmod(0o600)
        except OSError:
            pass
        _cache = data
        _cache_stamp = _stamp()
        return data


def reload() -> dict[str, Any]:
    global _cache, _cache_stamp
    with _lock:
        _cache = None
        _cache_stamp = None
    return load()


def is_installed() -> bool:
    return bool(load().get("installed"))


def db_url(driver: str = "mysql+pymysql") -> str:
    db = load()["db"]
    from urllib.parse import quote_plus

    # 测试环境用 sqlite（db.driver = "sqlite"），生产默认 MySQL
    if str(db.get("driver") or "").lower() == "sqlite":
        path = str(db.get("name") or "qkmd.db")
        if path == ":memory:":
            return "sqlite+pysqlite:///:memory:"
        return f"sqlite+pysqlite:///{path}"
    return (
        f"{driver}://{quote_plus(str(db['user']))}:{quote_plus(str(db['password']))}"
        f"@{db['host']}:{int(db['port'])}/{db['name']}?charset=utf8mb4"
    )


def server_url(driver: str = "mysql+pymysql") -> str:
    db = load()["db"]
    from urllib.parse import quote_plus

    return (
        f"{driver}://{quote_plus(str(db['user']))}:{quote_plus(str(db['password']))}"
        f"@{db['host']}:{int(db['port'])}/?charset=utf8mb4"
    )
