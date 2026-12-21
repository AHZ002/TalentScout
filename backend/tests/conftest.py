import asyncio
import sys
from collections.abc import Iterator

import pytest

from talentscout.config.settings import get_settings


@pytest.fixture
def recruiter_headers(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    token = "test-only-recruiter-token-for-talent-scout"
    monkeypatch.setenv("TALENTSCOUT_RECRUITER_TOKEN", token)
    get_settings.cache_clear()
    yield {"Authorization": f"Bearer {token}"}
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def event_loop_policy() -> asyncio.AbstractEventLoopPolicy:
    """Use a Selector event loop on Windows for Psycopg async tests."""
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()

    return asyncio.DefaultEventLoopPolicy()
