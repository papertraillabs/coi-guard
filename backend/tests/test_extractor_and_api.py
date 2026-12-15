"""Integration tests covering PDF extraction, portal upload, and compliance review."""

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app
from app.services.extractor import get_extractor
from app.services.extractor.regex_text import HeuristicACORD25Extractor

SAMPLE_PDF_TEXT = """ACORD CERTIFICATE OF LIABILITY INSURANCE
DATE (MM/DD/YYYY): 12/01/2026
PRODUCER: Apex Risk Advisors
producer@apexrisk.example.com

INSURED: Blue Ridge Electrical LLC

COMMERCIAL GENERAL LIABILITY
INSURER A: Travelers Indemnity Co
POLICY NUMBER: CGL-9948210
01/01/2026 01/01/2028
ADDL INSD: Y
SUBR WVD: Y
EACH OCCURRENCE $1,000,000
GENERAL AGGREGATE $2,000,000

AUTOMOBILE LIABILITY
INSURER B: Progressive Commercial
POLICY NUMBER: AUT-551203
01/01/2026 01/01/2028
COMBINED SINGLE LIMIT $1,000,000

WORKERS COMPENSATION
INSURER C: Hartford Casualty
POLICY NUMBER: WC-774120
01/01/2026 01/01/2028
E.L. EACH ACCIDENT $1,000,000

DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Apex General Contractors Inc is included as Additional Insured.

CERTIFICATE HOLDER: Apex General Contractors Inc
"""


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 48), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def test_end_to_end_vendor_magic_link_upload_and_reminder(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    test_engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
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
        org_resp = client.post(
            "/api/organizations",
            json={
                "name": "Apex General Contractors",
                "certificate_holder_name": "Apex General Contractors Inc",
            },
        )
        assert org_resp.status_code == 201
        org_id = org_resp.json()["id"]

        profile_resp = client.post(
            "/api/profiles",
            json={
                "organization_id": org_id,
                "name": "Standard Subcontractor",
                "required_coverages": {
                    "GL": {"each_occurrence": 1_000_000, "general_aggregate": 2_000_000},
                    "AUTO": {"combined_single_limit": 1_000_000},
                    "WORKERS_COMP": {},
                },
                "require_additional_insured": True,
                "require_certificate_holder_match": True,
            },
        )
        assert profile_resp.status_code == 201
        profile_id = profile_resp.json()["id"]

        vendor_resp = client.post(
            "/api/vendors",
            json={
                "organization_id": org_id,
                "requirement_profile_id": profile_id,
                "name": "Blue Ridge Electrical LLC",
                "contact_email": "ops@blueridge.example.com",
                "agent_email": "agent@apexrisk.example.com",
            },
        )
        assert vendor_resp.status_code == 201
        vendor_id = vendor_resp.json()["id"]

        link_resp = client.post(f"/api/vendors/{vendor_id}/upload-link")
        assert link_resp.status_code == 201
        token = link_resp.json()["token"]

        portal_html = client.get(f"/portal/{token}")
        assert portal_html.status_code == 200
        assert "Blue Ridge Electrical LLC" in portal_html.text

        pdf_bytes = _make_pdf_bytes(SAMPLE_PDF_TEXT)
        upload_resp = client.post(
            f"/api/portal/{token}",
            files={"file": ("coi.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload_resp.status_code == 201, upload_resp.text
        payload = upload_resp.json()
        assert payload["status"] == "compliant"
        assert payload["extracted_data"]["insured_name"] == "Blue Ridge Electrical LLC"

        cert_id = payload["certificate_id"]
        pdf_download = client.get(f"/api/certs/{cert_id}/pdf")
        assert pdf_download.status_code == 200
        assert pdf_download.headers["content-type"] == "application/pdf"
        assert pdf_download.headers["content-disposition"].startswith("inline")

        remind_resp = client.post(f"/api/vendors/{vendor_id}/remind")
        assert remind_resp.status_code == 201
        assert "agent@apexrisk.example.com" in remind_resp.json()["sent_to"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_heuristic_extractor_handles_multiline_labels_and_description_prose():
    messy_text = """ACORD 25 CERTIFICATE OF LIABILITY INSURANCE
DATE (MM/DD/YYYY)
12/14/26
INSURED
Northstar Mechanical Inc
1200 Industrial Pkwy
COMMERCIAL GENERAL LIABILITY
01/01/26
01/01/28
ADDL INSD X
EACH OCCURRENCE 1,000,000
GENERAL AGGREGATE 2,000,000
DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Certificate holder is listed as Additional Insured on GL.
CERTIFICATE HOLDER
Apex General Contractors Inc
500 Main St
"""
    extracted = HeuristicACORD25Extractor().extract_from_text(messy_text)
    assert extracted.insured_name == "Northstar Mechanical Inc"
    assert extracted.certificate_holder == "Apex General Contractors Inc"
    assert extracted.description_of_operations is not None
    assert "Additional Insured" in extracted.description_of_operations
    assert extracted.policies[0].limits["each_occurrence"] == 1_000_000


def test_heuristic_extractor_does_not_leak_adjacent_section_headers():
    blank_boxes_text = """ACORD CERTIFICATE OF LIABILITY INSURANCE
PRODUCER
INSURED
COVERAGES
COMMERCIAL GENERAL LIABILITY
EACH OCCURRENCE $1,000,000
CERTIFICATE HOLDER
CANCELLATION
AUTHORIZED REPRESENTATIVE
"""
    extracted = HeuristicACORD25Extractor().extract_from_text(blank_boxes_text)
    assert extracted.producer_name is None
    assert extracted.insured_name is None
    assert extracted.certificate_holder is None
    assert "insured_name" in extracted.low_confidence_fields
    assert "certificate_holder" in extracted.low_confidence_fields


def test_cargo_extracted_from_description_of_operations():
    text = """ACORD CERTIFICATE OF LIABILITY INSURANCE
INSURED: FastLane Trucking LLC
COMMERCIAL GENERAL LIABILITY
01/01/2026 01/01/2028
EACH OCCURRENCE $1,000,000
DESCRIPTION OF OPERATIONS / LOCATIONS / VEHICLES
Motor Truck Cargo Policy #MTC-4401 Limit $100,000, 01/01/2026 - 01/01/2028.
CERTIFICATE HOLDER: Apex Brokers Inc
"""
    extracted = HeuristicACORD25Extractor().extract_from_text(text)
    cargo = [p for p in extracted.policies if p.policy_type == "CARGO"]
    assert len(cargo) == 1
    assert cargo[0].limits["limit"] == 100_000
    assert str(cargo[0].expiration_date) == "2028-01-01"


def test_auto_extractor_falls_back_to_local_ocr_on_scanned_pdf(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
    # Render a clean ACORD text page into a raster PNG and embed it in a PDF with no text layer.
    src = pymupdf.open()
    src.new_page().insert_text((40, 48), SAMPLE_PDF_TEXT, fontsize=11)
    pix = src[0].get_pixmap(dpi=150)
    src.close()

    scanned_pdf = tmp_path / "scanned.pdf"
    out = pymupdf.open()
    page = out.new_page()
    page.insert_image(page.rect, pixmap=pix)
    out.save(scanned_pdf)
    out.close()

    extractor = get_extractor("auto")
    extracted = extractor.extract(scanned_pdf)
    assert extractor.name == "auto:ocr"
    assert extracted.insured_name == "Blue Ridge Electrical LLC"
    assert any(p.policy_type == "GL" for p in extracted.policies)
