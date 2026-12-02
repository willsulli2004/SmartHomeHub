"""Talks to the Jarvis Core service over HTTP.

This file uses only aiohttp, not Home Assistant, so the repo's tests can run it
against the real service code (jarvis-core/tests/test_integration_client.py).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import aiohttp


class JarvisCoreError(Exception):
    """Jarvis Core could not be reached, or did not answer properly."""


class JarvisCoreAuthError(JarvisCoreError):
    """Jarvis Core refused the token."""


@dataclass(frozen=True)
class CoreReply:
    """Jarvis Core answered the request itself."""

    speech: str
    continue_conversation: bool
    handled_by: str


class JarvisCoreClient:
    def __init__(self, session: aiohttp.ClientSession, url: str, token: str) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}

    async def health(self, timeout: float = 5) -> str:
        """The service's version. Raises JarvisCoreError if it cannot be reached."""
        body = await self._request("GET", "/v1/health", None, timeout)
        return str(body.get("version", ""))

    async def converse(
        self,
        *,
        text: str,
        conversation_id: str,
        language: str,
        device_id: str | None,
        stage: str,
        timeout: float,
        satellite_id: str | None = None,
        extra_system_prompt: str | None = None,
    ) -> CoreReply | None:
        """Ask Jarvis Core. None means "let Home Assistant's own commands try"."""
        body = await self._request(
            "POST",
            "/v1/converse",
            {
                "text": text,
                "conversation_id": conversation_id,
                "language": language,
                "device_id": device_id,
                "satellite_id": satellite_id,
                "extra_system_prompt": extra_system_prompt,
                "stage": stage,
            },
            timeout,
        )
        if body.get("action") == "home_assistant":
            return None
        speech = body.get("speech")
        if body.get("action") != "reply" or not isinstance(speech, str) or not speech:
            raise JarvisCoreError("unexpected answer from Jarvis Core")
        return CoreReply(
            speech=speech,
            continue_conversation=bool(body.get("continue_conversation")),
            handled_by=str(body.get("handled_by", "")),
        )

    async def _request(self, method: str, path: str, payload: dict | None, timeout: float) -> dict:
        try:
            async with self._session.request(
                method,
                self._url + path,
                json=payload,
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as response:
                if response.status == 401:
                    raise JarvisCoreAuthError("Jarvis Core refused the token")
                if response.status != 200:
                    raise JarvisCoreError(f"Jarvis Core answered with status {response.status}")
                body = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
            raise JarvisCoreError(f"could not reach Jarvis Core: {type(error).__name__}") from error
        if not isinstance(body, dict):
            raise JarvisCoreError("unexpected answer from Jarvis Core")
        return body
