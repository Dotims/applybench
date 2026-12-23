"""Settings and fixtures shared by all tests."""

from collections.abc import AsyncIterator

import pytest
from hypothesis import HealthCheck, settings

from applybench.runner import served
from tests.fake_provider import FakeProvider

# The first text drawn in a fresh checkout builds a table of Unicode, which can take half a minute.
settings.register_profile("shared", deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("shared")


@pytest.fixture
async def served_provider(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeProvider]:
    """A provider of models on a port of its own."""
    monkeypatch.setenv("FAKE_KEY", "x")
    monkeypatch.setattr("applybench.gateway.proxy.PAUSES", ())
    fake = FakeProvider()
    async with served(fake.app) as origin:
        fake.origin = origin
        yield fake
