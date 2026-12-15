# COI Guard

Open-source **ACORD 25 (`acord25`) Certificate of Liability Insurance (COI)** parser, verification engine, and vendor compliance tracker.

Built as a simple, self-hosted, open-source alternative to enterprise COI tracking portals like **myCOI**, **TrustLayer**, **CertFocus**, and **BCS**—with zero subcontractor logins and zero vendor upload fees.

![COI Guard Demo](docs/demo.gif)

## Who It's For

- **Construction & General Contractors:** Automate subcontractor compliance, verify General Liability and Workers' Compensation limits, and catch missing Additional Insured or Waiver of Subrogation endorsements.
- **Property Management & Commercial Real Estate:** Streamline vendor onboarding and track expiring certificates across contractors, janitorial, HVAC, and maintenance vendors.
- **Freight Brokers & 3PLs:** Verify carrier Auto Liability and **Motor Truck Cargo** limits from ACORD 25 PDFs before dispatching loads.

## What It Does

- **Side-by-Side Review Dashboard (`/`):** Zero-build FastAPI web UI with a live ACORD 25 PDF viewer on the left, red/amber/green compliance checks and editable fields on the right, and 1-click *Approve* or *Reject & Send Fix Email*.
- **Passwordless Vendor Portal (`/portal/{token}`):** Send a magic link to subcontractors, suppliers, or carriers—they drop their ACORD 25 PDF with zero login required.
- **Pluggable Insurance Certificate Extraction (`EXTRACTOR_PROVIDER=auto` by default):**
  - `auto`: Runs instant offline PyMuPDF text parsing first, then automatically escalates on scanned or garbled-font PDFs to OpenAI (if configured), local Ollama (if running), or **local offline OCR** (`RapidOCR` / `tesseract`—zero API keys required).
  - `heuristic` / `ocr` / `ollama` / `openai`: Force a specific extractor directly.
- **Deterministic Compliance Rules:** Checks required policies (**Commercial General Liability**, **Automobile Liability**, **Workers' Compensation**, **Umbrella / Excess**, **Motor Truck Cargo**), minimum dollar limits, expiration dates, **Additional Insured**, **Waiver of Subrogation**, and **Certificate Holder** match.
- **Daily Expiry Scheduler & Chasing:** Background daily sweep (`POST /api/reminders/run-expiry-check`) re-evaluates upcoming/expired policies with duplicate-reminder cooldowns and logs/emails vendors + their insurance agents.

## Quickstart (Local Python with `uv`)

```bash
cd backend
uv sync --extra dev
uv run uvicorn app.main:app --reload
```

Open the compliance dashboard at `http://localhost:8000/` (and interactive API docs at `http://localhost:8000/docs`).

Generate synthetic sample ACORD 25 PDFs to test immediately:

```bash
uv run python ../examples/generate_sample_cois.py
```

## Quickstart (Docker Compose + Postgres)

```bash
docker compose up --build
```

## Running Tests

```bash
cd backend
uv run pytest
```

## Hosted Early Access & Feedback

Don't want to self-host with Docker, need custom ERP/TMS integrations, or want to share ACORD 25 workflow feedback?  
Fill out the short **[COI Guard Early Access & Feedback form](https://docs.google.com/forms/d/e/1FAIpQLSdB9mT9pHoUCx310g3bMgszj0PmOoIU1AVGkwCorbuaV1sF6w/viewform)** (no GitHub account required).

## Contributing

Contributions are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, linting/testing commands, and guidelines on adding ACORD 25 parser fixes or compliance rules.

## License

Copyright (c) 2026 Papertrail Labs. Licensed under the [GNU Affero General Public License v3.0 (AGPLv3)](LICENSE).
