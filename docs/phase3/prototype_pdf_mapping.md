# Prototype PDF extraction inventory

## Existing path

- `app/services/pdf_extract.py` is the prototype pipeline. It uses `pdfplumber` table/text extraction and falls back to `pypdf.PdfReader` text extraction.
- `app/api/v1/router.py` calls it from the legacy `POST /api/v1/ingest/{entity_type}` path through `_csv_bytes` for PDF uploads.
- It supports only invoice and packing-list PDFs, converts extracted fields into CSV bytes, then sends them through the existing CSV ingestion path (`app/services/ingestion.py`).
- `frontend/src/pages/Intake.tsx` exposes the legacy upload flow; `Implementation.tsx` is primarily the CSV mapping/report flow and accepts CSV files.
- Existing coverage is `tests/test_remaining.py::test_pdf_invoice_ingest` and `tests/test_remaining.py::test_sample_pdf_file_exists_or_buildable`, plus the sample generator `scripts/make_sample_pdf.py`.

## Reconciliation decisions

| Component | Decision | Phase 3 treatment |
|---|---|---|
| `app/services/pdf_extract.py` | Replace as the document-processing pipeline | New document jobs will use one canonical per-page PyMuPDF + Tesseract pipeline. No second PDF parser will be introduced. |
| Legacy `/ingest/{entity_type}` PDF conversion | Keep as clearly labelled legacy compatibility | Preserve Intake and existing tests. It remains a prototype CSV-ingestion compatibility path and will delegate to the canonical document text service where practical. |
| `frontend/src/pages/Intake.tsx` | Keep | Existing CSV/PDF Intake behavior must remain working while the Phase 3 document repository is added. |
| `frontend/src/pages/Implementation.tsx` | Keep | It remains the customer CSV mapping/report workflow and is not replaced by document upload. |
| `scripts/make_sample_pdf.py` and `data/samples/invoice_SHP-1001.pdf` | Keep | Existing fixture compatibility remains; Phase 3 synthetic document generators are additive. |

No Phase 4 extraction schemas, structured fields, confidence scoring, LLM classification, or `DOC_*` rules are included in this inventory or planned for Phase 3.
