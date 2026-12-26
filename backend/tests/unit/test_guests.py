from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from talentscout.api.guests import anonymous_signup
from talentscout.api.main import create_app
from talentscout.config.settings import get_settings
from talentscout.documents.processors.guest import GuestDocumentProcessor


@pytest.mark.parametrize(
    "enabled,limit,expected", [(False, 60, False), (True, 0, False), (True, 60, True)]
)
async def test_guest_status(monkeypatch, enabled, limit, expected):
    monkeypatch.setattr(get_settings(), "guest_enabled", enabled)
    monkeypatch.setattr(get_settings(), "guest_daily_operations", limit)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        response = await client.get("/guests/status")
        assert response.json() == {"enabled": expected}
        assert response.headers["cache-control"] == "no-store"


async def test_guest_disabled_and_request_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_enabled", False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        assert (await client.post("/guests", json={"captcha_token": "test"})).status_code == 503
        assert (await client.post("/guests", content=b"x" * 300000)).status_code == 413
        upload = f"/jobs/{uuid4()}/additional-interview-guidance"
        response = await client.post(upload, files={"file": ("x.txt", b"x" * 2200000)})
        assert response.status_code == 413


@pytest.mark.parametrize(
    "status,anonymous,expected",
    [
        (200, True, 200),
        (200, False, 503),
        (400, False, 400),
        (429, False, 429),
        (500, False, 503),
    ],
)
async def test_signup_contract(monkeypatch, status, anonymous, expected):
    settings = get_settings()
    monkeypatch.setattr(settings, "supabase_url", "https://test.invalid")
    monkeypatch.setattr(settings, "supabase_publishable_key", SecretStr("sb_publishable_test"))
    identity = uuid4()

    async def signup(self, url, headers, json):
        assert url == "https://test.invalid/auth/v1/signup"
        assert headers["apikey"] == "sb_publishable_test"
        assert json["gotrue_meta_security"]["captcha_token"] == "proof"
        return httpx.Response(
            status,
            request=httpx.Request("POST", url),
            json={
                "access_token": "temporary",
                "user": {"id": str(identity), "is_anonymous": anonymous},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", signup)
    if expected == 200:
        assert await anonymous_signup(settings, "proof") == identity
    else:
        with pytest.raises(HTTPException) as exc:
            await anonymous_signup(settings, "proof")
        assert exc.value.status_code == expected


@pytest.mark.parametrize(
    "data,mime",
    [
        (b"   ", "text/plain"),
        (b"%PDF-bad", "application/pdf"),
        (b"a" * 20001, "text/plain"),
        (b"a\x00", "text/plain"),
        (b"hello", "application/pdf"),
        (b"%PDF-1.4", "text/plain"),
    ],
)
async def test_reject_invalid_guest_content(data, mime):
    with pytest.raises(ValueError):
        await GuestDocumentProcessor().extract_text(data, mime)


async def test_guest_pdf_worker_extracts_text():
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 10 Td (Check retry policy) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = BytesIO()
    writer.write(buf)
    result = await GuestDocumentProcessor().extract_text(buf.getvalue(), "application/pdf")
    assert result.strip() == "Check retry policy"
