"""Tests for the daily expiry sweep scheduler, cooldown deduplication, and review UI."""

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app

COI_EXPIRING_2027_03_01 = """ACORD CERTIFICATE OF LIABILITY INSURANCE
DATE (MM/DD/YYYY): 12/14/2026
INSURED: Horizon Roofing LLC

COMMERCIAL GENERAL LIABILITY
POLICY NUMBER: GL-2026
03/01/2026 03/01/2027
ADDL INSD: Y
EACH OCCURRENCE $1,000,000
GENERAL AGGREGATE $2,000,000

AUTOMOBILE LIABILITY
POLICY NUMBER: AU-2026
03/01/2026 03/01/2027
COMBINED SINGLE LIMIT $1,000,000

WORKERS COMPENSATION
POLICY NUMBER: WC-2026
03/01/2026 03/01/2027
E.L. EACH ACCIDENT $1,000,000

DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Apex General Contractors Inc is Additional Insured.

CERTIFICATE HOLDER: Apex General Contractors Inc
"""


def _pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((40, 48), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def test_dashboard_ui_and_expiry_sweep_lifecycle(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(settings, "enable_scheduler", False)

    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'sched.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=test_engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)

        # Dashboard HTML serves cleanly with side-by-side PDF iframe + review controls
        dash = client.get("/")
        assert dash.status_code == 200
        assert "COI Guard" in dash.text
        assert 'id="pdfFrame"' in dash.text

        org = client.post(
            "/api/organizations",
            json={
                "name": "Apex General Contractors Inc",
                "certificate_holder_name": "Apex General Contractors Inc",
            },
        ).json()
        prof = client.post(
            "/api/profiles",
            json={"organization_id": org["id"], "name": "Standard Sub"},
        ).json()
        vendor = client.post(
            "/api/vendors",
            json={
                "organization_id": org["id"],
                "requirement_profile_id": prof["id"],
                "name": "Horizon Roofing LLC",
                "contact_email": "ops@horizon.example.com",
                "agent_email": "agent@horizon.example.com",
            },
        ).json()
        token = client.post(f"/api/vendors/{vendor['id']}/upload-link").json()["token"]

        up = client.post(
            f"/api/portal/{token}",
            files={"file": ("horizon.pdf", _pdf_bytes(COI_EXPIRING_2027_03_01), "application/pdf")},
        )
        assert up.status_code == 201
        assert up.json()["status"] == "compliant"

        vendors_list = client.get("/api/vendors").json()
        assert vendors_list[0]["latest_certificate_id"] == up.json()["certificate_id"]
        assert vendors_list[0]["earliest_expiration"] == "2027-03-01"

        # Sweep 15 days before 2027-03-01 -> flips to expiring_soon and sends 1 reminder.
        sweep1 = client.post("/api/reminders/run-expiry-check?as_of=2027-02-14").json()
        assert sweep1["checked"] == 1
        assert sweep1["status_updated"] == 1
        assert sweep1["reminders_sent"] == 1

        # Running again immediately respects cooldown and sends 0 duplicate reminders.
        sweep2 = client.post("/api/reminders/run-expiry-check?as_of=2027-02-15").json()
        assert sweep2["reminders_sent"] == 0

        # Sweep after 2027-03-01 -> flips to expired and sends a new 'expired' reminder.
        sweep3 = client.post("/api/reminders/run-expiry-check?as_of=2027-03-05").json()
        assert sweep3["status_updated"] == 1
        assert sweep3["reminders_sent"] == 1

        reminders = client.get("/api/reminders").json()
        assert [r["reason"] for r in reminders] == ["expired", "expiring_soon"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
