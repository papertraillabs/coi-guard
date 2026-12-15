"""Vendor management, magic upload link generation, and reminder triggers."""

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import (
    Certificate,
    Organization,
    RequirementProfile,
    Vendor,
)
from app.schemas.api import ReminderOut, UploadLinkOut, VendorCreate, VendorOut
from app.services.notifier import dispatch_vendor_reminder, issue_upload_link

router = APIRouter(prefix="/api/vendors", tags=["vendors"])


@router.post("", response_model=VendorOut, status_code=201)
def create_vendor(payload: VendorCreate, db: Session = Depends(get_db)):
    if not db.get(Organization, payload.organization_id):
        raise HTTPException(status_code=404, detail="Organization not found")
    if not db.get(RequirementProfile, payload.requirement_profile_id):
        raise HTTPException(status_code=404, detail="Requirement profile not found")

    vendor = Vendor(**payload.model_dump())
    db.add(vendor)
    db.commit()
    db.refresh(vendor)
    return vendor


@router.get("", response_model=List[VendorOut])
def list_vendors(db: Session = Depends(get_db)):
    vendors = db.query(Vendor).order_by(Vendor.created_at.desc()).all()
    results: List[VendorOut] = []
    for vendor in vendors:
        latest_cert = (
            db.query(Certificate)
            .filter(Certificate.vendor_id == vendor.id)
            .order_by(Certificate.uploaded_at.desc())
            .first()
        )
        earliest_exp: Optional[date] = None
        if latest_cert and latest_cert.validation_result:
            raw_exp = latest_cert.validation_result.get("earliest_expiration")
            if raw_exp:
                earliest_exp = date.fromisoformat(raw_exp)
        results.append(
            VendorOut(
                id=vendor.id,
                organization_id=vendor.organization_id,
                requirement_profile_id=vendor.requirement_profile_id,
                name=vendor.name,
                contact_email=vendor.contact_email,
                agent_email=vendor.agent_email,
                compliance_status=vendor.compliance_status,
                latest_certificate_id=latest_cert.id if latest_cert else None,
                earliest_expiration=earliest_exp,
                created_at=vendor.created_at,
            )
        )
    return results


@router.post("/{vendor_id}/upload-link", response_model=UploadLinkOut, status_code=201)
def create_upload_link(vendor_id: str, db: Session = Depends(get_db)):
    if not db.get(Vendor, vendor_id):
        raise HTTPException(status_code=404, detail="Vendor not found")
    return issue_upload_link(db, vendor_id)


@router.post("/{vendor_id}/remind", response_model=ReminderOut, status_code=201)
def remind_vendor(vendor_id: str, db: Session = Depends(get_db)):
    vendor = db.get(Vendor, vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    return dispatch_vendor_reminder(db, vendor)
