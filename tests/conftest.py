from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def local_test_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dusk only answers on a local address, and the test client calls itself "testserver"."""
    original = TestClient.__init__

    def init(self: TestClient, *args: Any, **kwargs: Any) -> None:
        kwargs["headers"] = {"Host": "127.0.0.1:4173", **(kwargs.get("headers") or {})}
        original(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", init)
