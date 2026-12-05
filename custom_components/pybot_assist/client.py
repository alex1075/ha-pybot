"""Talks to the PyBot server (the PyBot server App, or any host running server.py)."""
from __future__ import annotations

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=25)


class PyBotError(Exception):
    """The PyBot server could not be reached or answered badly."""


class PyBotClient:
    def __init__(self, session: aiohttp.ClientSession, url: str, token: str | None = None) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def _post(self, path: str, payload: dict) -> dict:
        try:
            async with self._session.post(f"{self._url}{path}", json=payload,
                                          headers=self._headers, timeout=TIMEOUT) as resp:
                if resp.status == 401:
                    raise PyBotError("the PyBot server rejected the token")
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise PyBotError(str(err) or type(err).__name__) from err

    async def health(self) -> dict:
        try:
            async with self._session.get(f"{self._url}/health", timeout=aiohttp.ClientTimeout(total=10)) as resp:
                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise PyBotError(str(err) or type(err).__name__) from err

    async def turn(self, text: str, conversation_id: str) -> dict:
        return await self._post("/turn", {"text": text, "conversation_id": conversation_id})

    async def reset(self, conversation_id: str) -> None:
        await self._post("/reset", {"conversation_id": conversation_id})
