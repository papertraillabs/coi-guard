"""Certificate review, PDF streaming, and manual override routes."""

from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import Certificate
from app.schemas.acord25 import ACORD25Extraction
from app.schemas.api import CertificateOut, CertificateReviewIn
from app.services.validator import validate_certificate

router = APIRouter(prefix="/api/certs", tags=["certificates"])


@router.get("", response_model=List[CertificateOut])
def list_certificates(db: Session = Depends(get_db)):
    return db.query(Certificate).order_by(Certificate.uploaded_at.desc()).all()


@router.get("/{cert_id}", response_model=CertificateOut)
def get_certificate(cert_id: str, db: Session = Depends(get_db)):
    cert = db.get(Certificate, cert_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return cert


@router.get("/{cert_id}/pdf")
def download_certificate_pdf(
    cert_id: str,
    download: bool = False,
    db: Session = Depends(get_db),
):
    cert = db.get(Certificate, cert_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    pdf_path = Path(cert.file_path)
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on disk")
    disposition = "attachment" if download else "inline"
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        filename=cert.file_name,
        content_disposition_type=disposition,
    )


@router.post("/{cert_id}/review", response_model=CertificateOut)
def review_certificate(
    cert_id: str,
    payload: CertificateReviewIn,
    db: Session = Depends(get_db),
):
    """Allow a human compliance reviewer to correct extracted JSON or approve/reject."""
    cert = db.get(Certificate, cert_id)
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")

    if payload.extracted_data is not None:
        cert.extracted_data = payload.extracted_data.model_dump(mode="json")
        profile = cert.vendor.profile
        org = cert.vendor.organization
        revalidated = validate_certificate(
            payload.extracted_data,
            required_coverages=profile.required_coverages,
            expected_certificate_holder=org.certificate_holder_name,
            require_additional_insured=profile.require_additional_insured,
            require_waiver_of_subrogation=profile.require_waiver_of_subrogation,
            require_certificate_holder_match=profile.require_certificate_holder_match,
            expiring_soon_days=profile.expiring_soon_days,
        )
        cert.validation_result = revalidated.model_dump(mode="json")
    else:
        # Ensure existing JSON still validates against the schema.
        ACORD25Extraction.model_validate(cert.extracted_data)

    cert.status = payload.status
    cert.reviewed_by = payload.reviewed_by
    cert.review_notes = payload.review_notes
    cert.vendor.compliance_status = payload.status

    db.commit()
    db.refresh(cert)
    return cert
