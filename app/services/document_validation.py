"""Strict upload validation for Phase 3 documents."""

import io
from dataclasses import dataclass

from PIL import Image

from app.core.config import get_settings
from app.core.errors import AppError


@dataclass(frozen=True)
class ValidatedUpload:
    mime_type: str
    page_count: int
    width: int | None = None
    height: int | None = None


def validate_upload(filename: str, content_type: str | None, data: bytes) -> ValidatedUpload:
    settings = get_settings()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise AppError("upload_too_large", f"Files must be <= {settings.max_upload_mb} MB.", status=413)
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix not in {"pdf", "png", "jpg", "jpeg"}:
        raise AppError("unsupported_extension", "Only PDF, PNG, and JPG files are allowed.", status=415)
    declared = (content_type or "").split(";")[0].strip().lower()
    accepted = {
        "pdf": {"application/pdf", "application/x-pdf"},
        "png": {"image/png"},
        "jpg": {"image/jpeg", "image/jpg", "image/pjpeg"},
        "jpeg": {"image/jpeg", "image/jpg", "image/pjpeg"},
    }[suffix]
    if declared not in {"", "application/octet-stream"} and declared not in accepted:
        raise AppError("mime_mismatch", "The declared content type does not match the file extension.", status=415)
    if data.startswith(b"%PDF-") and suffix == "pdf":
        try:
            try:
                import fitz

                with fitz.open(stream=data, filetype="pdf") as pdf:
                    if pdf.is_encrypted:
                        raise AppError("encrypted_pdf", "Encrypted PDFs are not accepted.", status=422)
                    pages = len(pdf)
            except (ImportError, ModuleNotFoundError):
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(data))
                if reader.is_encrypted:
                    raise AppError("encrypted_pdf", "Encrypted PDFs are not accepted.", status=422)
                pages = len(reader.pages)
            if pages == 0 or pages > settings.max_pages:
                raise AppError("too_many_pages", f"PDFs must contain 1-{settings.max_pages} pages.", status=422)
            return ValidatedUpload("application/pdf", pages)
        except AppError:
            raise
        except Exception as exc:
            raise AppError("corrupt_pdf", "The PDF is corrupt or cannot be opened.", status=422) from exc
    if suffix == "pdf":
        raise AppError("invalid_magic", "The PDF extension does not match its file signature.", status=415)
    expected = b"\x89PNG\r\n\x1a\n" if suffix == "png" else b"\xff\xd8\xff"
    if not data.startswith(expected):
        raise AppError("invalid_magic", "The image extension does not match its file signature.", status=415)
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            if width * height > settings.max_image_pixels:
                raise AppError("image_too_large", "Image pixel dimensions exceed the configured limit.", status=422)
            image.verify()
            return ValidatedUpload("image/png" if suffix == "png" else "image/jpeg", 1, width, height)
    except AppError:
        raise
    except Exception as exc:
        raise AppError("corrupt_image", "The image is corrupt or cannot be opened.", status=422) from exc
