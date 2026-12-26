"""Validate demo guidance before storing text or calling the embedding provider."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

from talentscout.documents.processor import DocumentProcessor

MAX_UPLOAD = 2 * 1024 * 1024
_worker = Path(__file__).resolve().parents[1] / "pdf_extract.py"
_pdf_slot = asyncio.Semaphore(1)


class GuestDocumentProcessor(DocumentProcessor):
    async def extract_text(self, content: bytes, content_type: str) -> str:
        if content_type == "application/pdf" and content.startswith(b"%PDF-"):
            try:
                async with _pdf_slot:
                    result = await asyncio.to_thread(
                        subprocess.run,
                        [sys.executable, "-I", str(_worker)],
                        input=content,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        env={k: os.environ[k] for k in ("SYSTEMROOT", "PATH") if k in os.environ},
                        timeout=10,
                        check=True,
                    )
                text = result.stdout.decode("utf-8")
            except subprocess.SubprocessError:
                raise ValueError("Unreadable or oversized PDF") from None
        elif content_type == "text/plain" and not content.startswith(b"%PDF-"):
            text = content.decode("utf-8-sig")
        else:
            raise ValueError("Unsupported file content")
        if not text.strip() or len(text) > 20000 or "\x00" in text:
            raise ValueError("Invalid guidance text")
        return text
