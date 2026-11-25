"""密码哈希与签名会话，只用标准库 + itsdangerous。"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any

from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import config

COOKIE_NAME = "qkmd_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 天
_PBKDF2_ROUNDS = 200_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), _PBKDF2_ROUNDS
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("ascii"), int(rounds)
        ).hex()
        return hmac.compare_digest(calc, digest)
    except Exception:
        return False


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.load()["secret_key"], salt="qkmd-session")


def make_session(username: str) -> str:
    return _serializer().dumps({"u": username, "t": int(time.time())})


def read_session(token: str | None) -> str | None:
    if not token:
        return None
    try:
        data: Any = _serializer().loads(token, max_age=SESSION_MAX_AGE)
        if isinstance(data, dict) and data.get("u"):
            return str(data["u"])
    except BadSignature:
        return None
    except Exception:
        return None
    return None


def safe_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
