"""Idempotent parse/OCR stages for document jobs."""

import io
import time
import uuid
from datetime import UTC, datetime, timedelta

from PIL import Image, ImageEnhance, ImageOps
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Document, DocumentPage, Job
from app.storage.local import get_storage


def _page_text(page) -> str:
    return (page.get_text("text") or "").strip()


def _open_source(data: bytes, mime_type: str):
    import fitz

    filetype = "pdf" if mime_type == "application/pdf" else ("png" if mime_type == "image/png" else "jpg")
    return fitz.open(stream=data, filetype=filetype)


def _ocr_page(page) -> tuple[str, float, int, int]:
    import pytesseract

    pixmap = page.get_pixmap(dpi=200, alpha=False)
    image = Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("L")
    image = ImageOps.exif_transpose(image)
    image = ImageOps.autocontrast(image)
    image = ImageEnhance.Contrast(image).enhance(1.25)
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    words: list[str] = []
    confidences: list[float] = []
    for word, raw_conf in zip(data.get("text", []), data.get("conf", []), strict=False):
        word = word.strip()
        try:
            confidence = float(raw_conf)
        except (TypeError, ValueError):
            confidence = -1
        if word:
            words.append(word)
            if confidence >= 0:
                confidences.append(confidence)
    return " ".join(words), (sum(confidences) / len(confidences) if confidences else 0.0), image.width, image.height


def parse_document(session: Session, document: Document) -> bool:
    """Replace all page rows from the source and return whether OCR is needed."""
    data = get_storage().read(document.storage_key)
    session.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))
    needs_ocr = False
    try:
        with _open_source(data, document.mime_type) as source:
            for number, page in enumerate(source, start=1):
                text = _page_text(page)
                rect = page.rect
                needs_ocr = needs_ocr or len(text.strip()) < 30
                session.add(DocumentPage(
                    document_id=document.id,
                    page_no=number,
                    text=text,
                    text_source="text",
                    width=int(rect.width),
                    height=int(rect.height),
                ))
            document.page_count = len(source)
    except (ImportError, ModuleNotFoundError):
        if document.mime_type != "application/pdf":
            raise
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            needs_ocr = needs_ocr or len(text) < 30
            session.add(DocumentPage(
                document_id=document.id,
                page_no=number,
                text=text,
                text_source="text",
                width=int(float(page.mediabox.width)),
                height=int(float(page.mediabox.height)),
            ))
        document.page_count = len(reader.pages)
    document.status = "processing" if needs_ocr else "parsed"
    document.status_message = "OCR queued for low-text pages." if needs_ocr else "Text parsed."
    document.version += 1
    return needs_ocr


def ocr_document(session: Session, document: Document) -> None:
    data = get_storage().read(document.storage_key)
    with _open_source(data, document.mime_type) as source:
        pages = session.scalars(select(DocumentPage).where(DocumentPage.document_id == document.id).order_by(DocumentPage.page_no)).all()
        for page_row in pages:
            if len((page_row.text or "").strip()) >= 30:
                continue
            try:
                source_page = source[page_row.page_no - 1]
                text, confidence, width, height = _ocr_page(source_page)
                page_row.text = text
                page_row.text_source = "ocr"
                page_row.ocr_confidence = round(confidence, 2)
                page_row.width = width
                page_row.height = height
            except Exception as exc:  # one bad page must not fail the document
                page_row.text = ""
                page_row.text_source = "ocr"
                page_row.ocr_confidence = 0
                document.status_message = f"Page {page_row.page_no} OCR quality low: {exc}"
    document.status = "parsed"
    document.status_message = document.status_message or "Text and OCR complete."
    document.version += 1


def enqueue_document(session: Session, document: Document) -> Job:
    job = Job(document_id=document.id, stage="parse", status="queued", payload={"document_id": str(document.id)})
    session.add(job)
    return job


def recover_expired_jobs(session: Session) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=get_settings().worker_lock_seconds)
    result = session.execute(
        update(Job)
        .where(Job.status == "running", Job.locked_at < cutoff)
        .values(status="queued", locked_by=None, locked_at=None, run_after=datetime.now(UTC), last_error="Recovered expired worker lock")
    )
    return result.rowcount or 0


def claim_next_job(session: Session, worker_id: str) -> uuid.UUID | None:
    recover_expired_jobs(session)
    now = datetime.now(UTC)
    job = session.scalar(
        select(Job)
        .where(Job.status == "queued", Job.run_after <= now)
        .order_by(Job.run_after, Job.created_at)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        session.commit()
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_by = worker_id
    job.locked_at = now
    job.started_at = now
    session.commit()
    return job.id


def execute_job(session: Session, job_id: uuid.UUID) -> None:
    job = session.get(Job, job_id)
    if job is None or job.status != "running":
        return
    document = session.get(Document, job.document_id)
    started = time.perf_counter()
    try:
        document.status = "processing"
        if job.stage == "parse":
            needs_ocr = parse_document(session, document)
            if needs_ocr:
                session.add(Job(document_id=document.id, stage="ocr", status="queued", payload={"document_id": str(document.id)}))
        elif job.stage == "ocr":
            ocr_document(session, document)
        job.status = "succeeded"
        job.last_error = ""
        job.finished_at = datetime.now(UTC)
        job.duration_ms = int((time.perf_counter() - started) * 1000)
        job.locked_by = None
        job.locked_at = None
        session.commit()
    except Exception as exc:  # noqa: BLE001 - job boundary records failure
        session.rollback()
        job = session.get(Job, job_id)
        document = session.get(Document, job.document_id) if job else None
        if job is None:
            return
        job.last_error = str(exc)[:2000]
        job.locked_by = None
        job.locked_at = None
        job.finished_at = datetime.now(UTC)
        job.duration_ms = int((time.perf_counter() - started) * 1000)
        if job.attempts >= job.max_attempts:
            job.status = "dead"
            if document:
                document.status = "failed"
                document.status_message = "Processing dead-lettered after maximum attempts."
        else:
            job.status = "queued"
            job.run_after = datetime.now(UTC) + timedelta(seconds=min(300, 2 ** job.attempts))
            if document:
                document.status = "uploaded"
        session.commit()
