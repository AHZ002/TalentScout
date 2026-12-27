import asyncio
import os
import sys
from collections.abc import Iterator

import pytest

from talentscout.config.settings import Settings, get_settings


def pytest_configure(config: pytest.Config) -> None:
    """Isolate settings before test collection imports the API and creates the engine."""
    patch = pytest.MonkeyPatch()
    config.add_cleanup(patch.undo)
    patch.setitem(Settings.model_config, "env_file", None)
    for name in list(os.environ):
        if name.startswith("TALENTSCOUT_") and not name.startswith("TALENTSCOUT_TEST_"):
            patch.delenv(name)
    patch.setenv(
        "TALENTSCOUT_DATABASE_URL",
        os.environ.get(
            "TALENTSCOUT_TEST_DATABASE_URL",
            "postgresql+psycopg://postgres:local_test@127.0.0.1:55876/talentscout_test",
        ),
    )
    get_settings.cache_clear()


@pytest.fixture
def live_jina(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only the tests requesting this fixture may use the dedicated provider key."""
    key = os.environ.get("TALENTSCOUT_TEST_JINA_API_KEY")
    if not key:
        pytest.skip("Set TALENTSCOUT_TEST_JINA_API_KEY to run live Jina tests")
    monkeypatch.setenv("TALENTSCOUT_JINA_API_KEY", key)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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
