"""Shared pytest fixtures (tasks.md T006).

- ``data_root``: a temporary data root with ``current/`` and ``next/``, exported as
  ``MOVIE_DW_DATA_DIR`` so the pipeline never touches the real ``data/`` folder.
- ``fake_opener``: a stand-in for ``urllib`` that returns scripted TMDB responses in order.
- ``no_sleep``: replaces ``time.sleep`` with a recorder so backoff tests run instantly.
"""

from __future__ import annotations

import io
import json
import time
import urllib.error
from dataclasses import dataclass, field
from email.message import Message
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "data"
    (root / "current").mkdir(parents=True)
    (root / "next").mkdir(parents=True)
    monkeypatch.setenv("MOVIE_DW_DATA_DIR", str(root))
    return root


@dataclass
class ScriptedResponse:
    """One scripted reply. ``body`` may be a dict/list (sent as JSON) or raw text.

    Set ``raise_error`` to an exception instance (e.g. ``TimeoutError()``) to simulate a
    timeout or connection error instead of an HTTP reply.
    """

    status: int = 200
    body: Any = None
    headers: dict[str, str] = field(default_factory=dict)
    raise_error: BaseException | None = None

    def text(self) -> str:
        if self.body is None:
            return ""
        if isinstance(self.body, str):
            return self.body
        return json.dumps(self.body)


class _FakeHTTPResponse(io.BytesIO):
    def __init__(self, reply: ScriptedResponse, url: str) -> None:
        super().__init__(reply.text().encode("utf-8"))
        self.status = reply.status
        self.code = reply.status
        self.url = url
        self.headers = Message()
        for key, value in reply.headers.items():
            self.headers[key] = value

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class FakeOpener:
    """Callable like ``urllib.request.urlopen(request, timeout=...)``.

    Replies are consumed in order. Non-2xx statuses raise ``urllib.error.HTTPError``, as
    ``urlopen`` does. Every request is recorded in ``requests`` for assertions.
    """

    def __init__(self) -> None:
        self.replies: list[ScriptedResponse] = []
        self.requests: list[Any] = []

    def script(self, *replies: ScriptedResponse) -> "FakeOpener":
        self.replies.extend(replies)
        return self

    def __call__(self, request: Any, timeout: float | None = None) -> _FakeHTTPResponse:
        self.requests.append(request)
        if not self.replies:
            raise AssertionError("FakeOpener: no scripted response left")
        reply = self.replies.pop(0)
        if reply.raise_error is not None:
            raise reply.raise_error
        url = request.full_url if hasattr(request, "full_url") else str(request)
        response = _FakeHTTPResponse(reply, url)
        if not 200 <= reply.status < 300:
            raise urllib.error.HTTPError(url, reply.status, "scripted", response.headers, response)
        return response


@pytest.fixture
def fake_opener() -> FakeOpener:
    return FakeOpener()


@pytest.fixture
def scripted() -> type[ScriptedResponse]:
    """Gives tests the ``ScriptedResponse`` class without importing conftest."""
    return ScriptedResponse


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace ``time.sleep`` with a no-op; returns the list of requested delays."""
    delays: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda seconds: delays.append(seconds))
    return delays
