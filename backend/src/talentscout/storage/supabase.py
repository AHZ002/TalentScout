"""Supabase Storage implementation of the document storage interface."""

from pathlib import Path
from re import fullmatch
from urllib.parse import quote
from uuid import uuid4

import httpx

from talentscout.storage.base import StorageService


class SupabaseStorageService(StorageService):
    """Store uploaded documents in a private Supabase Storage bucket."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Initialize the Supabase Storage client configuration."""
        if not supabase_url.strip():
            raise ValueError("Supabase URL must be configured")

        if not service_role_key.strip():
            raise ValueError("Supabase service role key must be configured")

        if not bucket.strip() or "/" in bucket:
            raise ValueError("A valid Supabase Storage bucket is required")

        self.base_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key
        self.bucket = bucket
        self.timeout = timeout
        self.transport = transport

    def _object_url(self, storage_path: str) -> str:
        """Build an encoded URL for an object in the configured bucket."""
        bucket = quote(self.bucket, safe="")
        path = quote(storage_path, safe="/")

        return f"{self.base_url}/storage/v1/object/{bucket}/{path}"

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        """Build authenticated headers for the Supabase Storage API."""
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
        }

        if content_type is not None:
            headers["Content-Type"] = content_type

        return headers

    async def save(
        self,
        content: bytes,
        filename: str,
        content_type: str,
    ) -> str:
        """Upload a file and return its unique object path."""
        suffix = Path(filename.replace("\\", "/")).suffix.lower()

        if not fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            suffix = ""

        storage_path = f"{uuid4().hex}{suffix}"

        headers = self._headers(content_type)
        headers["x-upsert"] = "false"

        async with httpx.AsyncClient(
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            response = await client.post(
                self._object_url(storage_path),
                headers=headers,
                content=content,
            )

        response.raise_for_status()

        return storage_path

    async def delete(self, storage_path: str) -> None:
        """Permanently delete an object from the configured bucket."""
        if not fullmatch(r"[0-9a-f]{32}(?:\.[a-z0-9]{1,10})?", storage_path):
            raise ValueError("A valid storage object path is required")

        async with httpx.AsyncClient(
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            response = await client.delete(
                self._object_url(storage_path),
                headers=self._headers(),
            )

        response.raise_for_status()
