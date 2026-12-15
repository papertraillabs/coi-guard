# Contributing to COI Guard

Thanks for helping improve **COI Guard**! Pull requests, bug reports, and new ACORD 25 layout test cases are all welcome.

## Development Setup

```bash
cd backend
uv sync --extra dev
uv run uvicorn app.main:app --reload
```

- Dashboard UI: `http://127.0.0.1:8000/`
- Interactive API docs: `http://127.0.0.1:8000/docs`

Generate synthetic test PDFs into `examples/`:

```bash
uv run python ../examples/generate_sample_cois.py
```

## Running Checks

Before opening a pull request, make sure linting and all tests pass:

```bash
cd backend
uv run ruff check .
uv run pytest -v
```

## Where to Contribute

- **ACORD 25 Extraction (`backend/app/services/extractor/`):**
  - `regex_text.py` handles offline digital text extraction.
  - `ocr.py` handles rendered-page local OCR (`RapidOCR` / `tesseract`).
  - `llm.py` handles OpenAI / Ollama vision extraction.
  - `hybrid.py` orchestrates `EXTRACTOR_PROVIDER=auto` fallback.
  - To add a new extractor backend, subclass `CertificateExtractor` in `base.py` and register it in `__init__.py`.
- **Compliance Rules (`backend/app/services/validator.py`):**
  - Keep `validate_certificate()` pure and deterministic (no network or database calls).
  - Add unit tests for every new rule or edge case in `backend/tests/test_validator.py`.
- **Dashboard & Vendor Portal (`backend/app/static/index.html`, `backend/app/api/portal.py`):**
  - Keep the UI dependency-free so self-hosters don't need a separate Node build step.

## Reporting Extraction Bugs (Privacy Note)

**Never attach real, unredacted customer or subcontractor COI PDFs to public issues or PRs.**  
Instead, redact insured names, policy numbers, and emails—or reproduce the layout in a minimal synthetic text fixture under `backend/tests/`.

## Pull Request Checklist

1. Keep changes focused and small.
2. Add or update unit/integration tests for your change.
3. Confirm `uv run ruff check .` and `uv run pytest -v` both pass with zero errors.
4. Do not commit `.db` files, `uploads/`, `.env`, or real client PDFs.
