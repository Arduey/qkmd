"""数据模型：一个动作对应一份 Markdown 文档。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Document(Base):
    """action_id 即文档名，也是访问链接的最后一段。"""

    __tablename__ = "documents"

    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    content: Mapped[str] = mapped_column(Text, default="")
    # 单篇样式覆盖；空表示跟随后台的全局默认主题
    theme: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # 从 getquicker 抓到的动作名称，单独存一份，便于列表展示
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class AdminUser(Base):
    """只有一个管理员；密码哈希也存在这里，方便后台改密码。"""

    __tablename__ = "admin_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
