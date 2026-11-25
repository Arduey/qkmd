"""跨模块的异常类型。"""
from __future__ import annotations


class NeedLogin(Exception):
    """未登录：由 main 注册的处理器重定向到登录页。"""

    def __init__(self, to: str = "/login") -> None:
        self.to = to
        super().__init__(to)
