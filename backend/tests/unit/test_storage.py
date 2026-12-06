from pathlib import Path

import httpx
import pytest

from talentscout.config.settings import Settings
from talentscout.storage.factory import build_storage_service
from talentscout.storage.local import LocalStorageService
from talentscout.storage.supabase import SupabaseStorageService


@pytest.mark.asyncio
async def test_local_storage_saves_file(tmp_path: Path) -> None:
    """Verify that uploaded content is saved to local storage."""
    storage = LocalStorageService(tmp_path)

    storage_path = await storage.save(
        content=b"Hello TalentScout",
        filename="example.txt",
        content_type="text/plain",
    )

    saved_file = Path(storage_path)

    assert saved_file.exists()
    assert saved_file.read_bytes() == b"Hello TalentScout"
    assert saved_file.suffix == ".txt"


@pytest.mark.asyncio
async def test_local_storage_uses_safe_generated_filename(
    tmp_path: Path,
) -> None:
    """Verify that the original filename cannot control the storage path."""
    storage = LocalStorageService(tmp_path)

    storage_path = await storage.save(
        content=b"safe content",
        filename="../../unsafe.txt",
        content_type="text/plain",
    )

    saved_file = Path(storage_path)

    assert saved_file.parent == tmp_path
    assert saved_file.name != "../../unsafe.txt"
    assert saved_file.read_bytes() == b"safe content"


@pytest.mark.asyncio
async def test_local_storage_deletes_file(tmp_path: Path) -> None:
    """Verify that a stored file can be deleted."""
    storage = LocalStorageService(tmp_path)

    storage_path = await storage.save(
        content=b"delete me",
        filename="example.txt",
        content_type="text/plain",
    )

    saved_file = Path(storage_path)
    assert saved_file.exists()

    await storage.delete(storage_path)

    assert not saved_file.exists()


def test_storage_factory_uses_local_storage_by_default() -> None:
    """Build local storage when no alternate provider is configured."""
    storage = build_storage_service(Settings(_env_file=None))

    assert isinstance(storage, LocalStorageService)


@pytest.mark.asyncio
async def test_supabase_storage_uploads_file() -> None:
    """Verify that a file is uploaded using the authenticated Storage API."""
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"Key": request.url.path})

    storage = SupabaseStorageService(
        supabase_url="https://example.supabase.co",
        service_role_key="test-service-role-key",
        bucket="talentscout-documents",
        transport=httpx.MockTransport(handler),
    )

    storage_path = await storage.save(
        content=b"TalentScout document",
        filename="../../example.PDF",
        content_type="application/pdf",
    )

    assert storage_path.endswith(".pdf")
    assert "/" not in storage_path
    assert requests[0].method == "POST"
    assert requests[0].url.path.endswith(
        f"/talentscout-documents/{storage_path}"
    )
    assert requests[0].headers["apikey"] == "test-service-role-key"
    assert requests[0].headers["x-upsert"] == "false"
    assert requests[0].headers["content-type"] == "application/pdf"
    assert requests[0].content == b"TalentScout document"


@pytest.mark.asyncio
async def test_supabase_storage_deletes_file() -> None:
    """Verify that an object is deleted through the Storage API."""
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"message": "Successfully deleted"})

    storage = SupabaseStorageService(
        supabase_url="https://example.supabase.co",
        service_role_key="test-service-role-key",
        bucket="talentscout-documents",
        transport=httpx.MockTransport(handler),
    )
    storage_path = "a" * 32 + ".pdf"

    await storage.delete(storage_path)

    assert requests[0].method == "DELETE"
    assert requests[0].url.path.endswith(
        f"/talentscout-documents/{storage_path}"
    )
    assert requests[0].headers["apikey"] == "test-service-role-key"
