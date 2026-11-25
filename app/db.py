"""SQLAlchemy 连接与建表。引擎随配置变化重建。"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from . import config

_engine: Engine | None = None
_session_factory: sessionmaker | None = None
_lock = threading.RLock()


def reset_engine() -> None:
    """配置变更（安装完成）后调用。"""
    global _engine, _session_factory
    with _lock:
        if _engine is not None:
            try:
                _engine.dispose()
            except Exception:
                pass
        _engine = None
        _session_factory = None


def engine() -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = create_engine(
                config.db_url(),
                pool_pre_ping=True,
                pool_recycle=1800,
                future=True,
            )
        return _engine


def session_factory() -> sessionmaker:
    global _session_factory
    with _lock:
        if _session_factory is None:
            _session_factory = sessionmaker(bind=engine(), expire_on_commit=False, future=True)
        return _session_factory


@contextmanager
def session() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def ping() -> tuple[bool, str]:
    try:
        with engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "连接成功"
    except Exception as exc:  # pragma: no cover - 展示给用户
        return False, str(exc)


def ensure_database() -> tuple[bool, str]:
    """库不存在就建库（连接时不指定 database）。"""
    from sqlalchemy import create_engine as _create

    name = config.load()["db"]["name"]
    if not name.replace("_", "").isalnum():
        return False, "数据库名只能包含字母、数字、下划线"
    try:
        root = _create(config.server_url(), future=True, isolation_level="AUTOCOMMIT")
        with root.connect() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{name}` "
                    "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
        root.dispose()
        return True, "数据库就绪"
    except Exception as exc:
        return False, str(exc)


def create_all() -> None:
    from .models import Base

    Base.metadata.create_all(engine())
    _migrate()


# 轻量增量迁移：create_all 只建缺失的表，不会给已存在的表加列。
# 线上装过旧版本后升级时，必须把新列补上，否则查询会直接报 Unknown column。
_ADDED_COLUMNS: list[tuple[str, str, str]] = [
    # (表, 列, 列定义)
    ("documents", "theme", "VARCHAR(32) NULL"),
]


def _migrate() -> None:
    from sqlalchemy import inspect, text

    eng = engine()
    try:
        insp = inspect(eng)
        tables = set(insp.get_table_names())
        dialect = eng.dialect.name
        for table, column, ddl in _ADDED_COLUMNS:
            if table not in tables:
                continue
            cols = {c["name"] for c in insp.get_columns(table)}
            if column in cols:
                continue
            with eng.begin() as conn:
                if dialect == "sqlite":
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                else:
                    conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {ddl}"))
    except Exception:
        # 迁移失败不阻断启动：缺列只影响新功能，旧数据仍可访问
        pass
