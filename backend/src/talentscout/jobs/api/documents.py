from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.api.access import require_job
from talentscout.api.guests import check_upload_limit
from talentscout.config.settings import get_settings
from talentscout.db.models.document import Document
from talentscout.db.session import get_session
from talentscout.documents.chunker import DocumentChunker
from talentscout.documents.processors.basic import BasicDocumentProcessor
from talentscout.documents.processors.guest import MAX_UPLOAD, GuestDocumentProcessor
from talentscout.embeddings.jina import JinaEmbeddingService
from talentscout.jobs.repositories.document import DocumentRepository
from talentscout.jobs.repositories.document_chunk import DocumentChunkRepository
from talentscout.jobs.schemas.document import DocumentResponse
from talentscout.jobs.services.document import DocumentService
from talentscout.storage.factory import build_storage_service

router = APIRouter(
    prefix="/jobs/{job_id}/additional-interview-guidance",
    tags=["additional-interview-guidance"],
    dependencies=[Depends(require_job)],
)


def get_document_service(
    workspace_id: UUID | None = Depends(require_job),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> DocumentService:
    """Build the guidance service with database and file storage access."""
    repository = DocumentRepository(session)
    storage = build_storage_service(get_settings()) if workspace_id is None else None
    processor = BasicDocumentProcessor() if workspace_id is None else GuestDocumentProcessor()

    chunker = DocumentChunker()
    chunk_repository = DocumentChunkRepository(session)

    # Provides semantic embeddings for document chunks.
    embedding_service = JinaEmbeddingService()

    return DocumentService(
        repository=repository,
        storage=storage,
        processor=processor,
        chunker=chunker,
        chunk_repository=chunk_repository,
        embedding_service=embedding_service,
    )


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_guidance_document(
    job_id: UUID,
    file: UploadFile = File(...),
    workspace_id: UUID | None = Depends(require_job),
    session: AsyncSession = Depends(get_session, scope="function"),
    service: DocumentService = Depends(get_document_service),
) -> Document:
    """Upload optional Additional Interview Guidance for a hiring job."""

    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a filename",
        )

    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(413, "Choose a file up to 2 MB.")
    types = {"pdf": "application/pdf", "txt": "text/plain"}
    expected = types.get(file.filename.rpartition(".")[2].lower())
    if (
        not expected
        or file.content_type != expected
        or len(file.filename) > 255
        or any(c in file.filename for c in "/\\\x00")
        or "." not in file.filename
    ):
        raise HTTPException(415, "Choose a PDF or UTF-8 text file.")
    if workspace_id is not None:
        await check_upload_limit(session, workspace_id, job_id)
    try:
        return await service.create_guidance_document(
            job_id=job_id,
            content=content,
            filename=file.filename,
            content_type=expected,
        )
    except ValueError:
        raise HTTPException(
            422, "Use readable guidance up to 20,000 characters and 20 PDF pages."
        ) from None
    except (RuntimeError, httpx.HTTPError):
        raise HTTPException(503, "Guidance processing unavailable. Please retry later.") from None


@router.get(
    "",
    response_model=list[DocumentResponse],
)
async def list_guidance_documents(
    job_id: UUID,
    service: DocumentService = Depends(get_document_service),
) -> list[Document]:
    """List all Additional Interview Guidance for a hiring job."""
    return await service.list_guidance_documents(job_id)


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
)
async def get_guidance_document(
    job_id: UUID,
    document_id: UUID,
    service: DocumentService = Depends(get_document_service),
) -> Document:
    """Retrieve an Additional Interview Guidance document for a hiring job."""
    document = await service.get_guidance_document(document_id)

    if document is None or document.job_id != job_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Additional Interview Guidance document not found",
        )

    return document
