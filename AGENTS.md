# AGENTS.md

Guidelines for coding agents working in `coi-guard`.

## Commands (run from `backend/`)
- Install dev dependencies: `uv sync --extra dev`
- Lint: `uv run ruff check .`
- Tests: `uv run pytest -v`
- Run local server: `uv run uvicorn app.main:app --reload`

## Architecture & Guardrails
- **Keep extraction and validation separate:** `backend/app/services/extractor/` produces `ACORD25Extraction`; `backend/app/services/validator.py` runs pure, deterministic compliance checks with zero network or DB calls.
- **Zero-build UI:** `backend/app/static/index.html` and `/portal/{token}` in `backend/app/api/portal.py` are intentionally self-contained HTML/CSS/JS served by FastAPI. Do not introduce Node/npm/Vite build steps unless explicitly asked.
- **PDF inline preview:** Keep `content_disposition_type="inline"` as the default on `GET /api/certs/{cert_id}/pdf` in `backend/app/api/certs.py` so the side-by-side `<iframe>` renders instead of triggering a download.
- **Python 3.9 compatibility:** `backend/pyproject.toml` targets `>=3.9`. Use `typing.Optional`, `List`, `Dict`, `Tuple` for Pydantic/runtime-evaluated annotations instead of `X | Y` unions.
- **Test isolation:** Override `get_db` with a `tmp_path` SQLite DB, monkeypatch `settings.upload_dir` to `tmp_path`, and disable `settings.enable_scheduler = False` when using `TestClient` so tests never touch `./coi_guard.db` or `./uploads`.
- **No sensitive fixtures:** Never commit real customer/vendor COI PDFs, `.db` files, or API keys. Use synthetic PyMuPDF fixtures like `examples/generate_sample_cois.py`.
