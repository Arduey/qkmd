"""从 Quicker 开放接口拉取动作名称。"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Iterable

import httpx

API_URL = "https://getquicker.net/open/api/actions/getactioninfo"

# 30 分钟内最多自动更新一次
TITLE_TTL_SECONDS = 30 * 60


@dataclass
class TitleResult:
    action_id: str
    title: str | None
    error: str | None = None


def extract_title(payload: object) -> str | None:
    """兼容两种返回形状：{"data": {"title": ...}} 与顶层 {"title": ...}。"""
    if not isinstance(payload, dict):
        return None
    for holder in (payload.get("data"), payload):
        if isinstance(holder, dict):
            title = holder.get("title")
            if isinstance(title, str) and title.strip():
                return title.strip()
    return None


async def _one(client: httpx.AsyncClient, action_id: str) -> TitleResult:
    try:
        resp = await client.get(API_URL, params={"id": action_id})
        if resp.status_code != 200:
            return TitleResult(action_id, None, f"HTTP {resp.status_code}")
        return TitleResult(action_id, extract_title(resp.json()), None)
    except httpx.HTTPError as exc:
        return TitleResult(action_id, None, f"网络错误：{exc.__class__.__name__}")
    except ValueError:
        return TitleResult(action_id, None, "返回内容不是合法 JSON")


async def fetch_titles(action_ids: Iterable[str], concurrency: int = 6) -> list[TitleResult]:
    ids = [i for i in action_ids if i]
    if not ids:
        return []
    sem = asyncio.Semaphore(concurrency)
    headers = {
        "User-Agent": "qkmd-imagebed/1.0 (+https://getquicker.net)",
        "Accept": "application/json",
    }
    timeout = httpx.Timeout(12.0, connect=8.0)

    async with httpx.AsyncClient(headers=headers, timeout=timeout, follow_redirects=True) as client:
        async def run(aid: str) -> TitleResult:
            async with sem:
                return await _one(client, aid)

        return list(await asyncio.gather(*(run(aid) for aid in ids)))
