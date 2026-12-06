"""Factory for selecting the configured document storage provider."""

from pathlib import Path

from talentscout.config.settings import Settings
from talentscout.storage.base import StorageService
from talentscout.storage.local import LocalStorageService
from talentscout.storage.supabase import SupabaseStorageService


def build_storage_service(settings: Settings) -> StorageService:
    """Build the configured document storage implementation."""
    if settings.storage_backend == "supabase":
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise ValueError(
                "Supabase storage requires TALENTSCOUT_SUPABASE_URL "
                "and TALENTSCOUT_SUPABASE_SERVICE_ROLE_KEY"
            )

        return SupabaseStorageService(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            bucket=settings.supabase_storage_bucket,
        )

    return LocalStorageService(Path("storage/documents"))
