"""Passwordless magic-link upload portal for external vendors and subcontractors."""

import html
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.entities import Certificate, UploadToken
from app.schemas.api import PortalUploadResponse
from app.services.extractor import get_extractor
from app.services.validator import validate_certificate

router = APIRouter(tags=["portal"])


def _get_valid_token(db: Session, token: str) -> UploadToken:
    row = db.query(UploadToken).filter(UploadToken.token == token).first()
    if not row:
        raise HTTPException(status_code=404, detail="Upload link not found")
    expires_at = row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Upload link has expired")
    return row


@router.get("/portal/{token}", response_class=HTMLResponse)
def vendor_portal_page(token: str, db: Session = Depends(get_db)):
    """Lightweight zero-login HTML page where vendors drop their ACORD 25 PDF."""
    row = _get_valid_token(db, token)
    vendor_name = html.escape(row.vendor.name)
    org_name = html.escape(row.vendor.organization.name)
    safe_token = html.escape(token)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Upload COI — {vendor_name}</title>
  <style>
    body {{
      font-family: system-ui, sans-serif;
      max-width: 560px;
      margin: 4rem auto;
      padding: 0 1rem;
      color: #111;
    }}
    .card {{ border: 1px solid #e5e7eb; border-radius: 12px; padding: 1.5rem; }}
    button {{
      background: #111827;
      color: #fff;
      border: 0;
      border-radius: 8px;
      padding: 0.7rem 1.2rem;
      cursor: pointer;
    }}
    pre {{
      background: #f9fafb;
      padding: 1rem;
      border-radius: 8px;
      overflow-x: auto;
      font-size: 0.85rem;
    }}
  </style>
</head>
<body>
  <div class="card">
    <h2>Certificate of Insurance Upload</h2>
    <p><strong>Vendor:</strong> {vendor_name}<br/><strong>Requested by:</strong> {org_name}</p>
    <form id="coiForm">
      <input type="file" id="fileInput" name="file" accept="application/pdf" required /><br/><br/>
      <button type="submit">Upload &amp; Verify ACORD 25 PDF</button>
    </form>
    <pre id="result" style="display:none"></pre>
  </div>
  <script>
    document.getElementById('coiForm').addEventListener('submit', async (e) => {{
      e.preventDefault();
      const formData = new FormData();
      formData.append('file', document.getElementById('fileInput').files[0]);
      const res = await fetch('/api/portal/{safe_token}', {{ method: 'POST', body: formData }});
      const data = await res.json();
      const out = document.getElementById('result');
      out.style.display = 'block';
      out.textContent = JSON.stringify(data, null, 2);
    }});
  </script>
</body>
</html>"""


@router.post("/api/portal/{token}", response_model=PortalUploadResponse, status_code=201)
async def upload_coi_via_token(
    token: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Accept an ACORD 25 PDF via magic link, extract fields, and run compliance checks."""
    token_row = _get_valid_token(db, token)
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4()}.pdf"
    dest_path = upload_dir / safe_name

    content = await file.read()
    dest_path.write_bytes(content)

    extractor = get_extractor()
    extraction = extractor.extract(dest_path)

    vendor = token_row.vendor
    profile = vendor.profile
    org = vendor.organization

    validation = validate_certificate(
        extraction,
        required_coverages=profile.required_coverages,
        expected_certificate_holder=org.certificate_holder_name,
        require_additional_insured=profile.require_additional_insured,
        require_waiver_of_subrogation=profile.require_waiver_of_subrogation,
        require_certificate_holder_match=profile.require_certificate_holder_match,
        expiring_soon_days=profile.expiring_soon_days,
    )

    cert = Certificate(
        vendor_id=vendor.id,
        file_name=file.filename,
        file_path=str(dest_path),
        extractor_used=extractor.name,
        extracted_data=extraction.model_dump(mode="json"),
        validation_result=validation.model_dump(mode="json"),
        status=validation.overall_status,
    )
    vendor.compliance_status = validation.overall_status
    token_row.used_at = datetime.now(timezone.utc)

    db.add(cert)
    db.commit()
    db.refresh(cert)

    return PortalUploadResponse(
        certificate_id=cert.id,
        vendor_id=vendor.id,
        status=cert.status,
        extracted_data=extraction,
        validation_result=validation,
    )
