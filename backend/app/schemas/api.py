"""API request and response schemas."""

from datetime import date, datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from app.schemas.acord25 import ACORD25Extraction, ValidationResult


class OrganizationCreate(BaseModel):
    name: str
    certificate_holder_name: str


class OrganizationOut(BaseModel):
    id: str
    name: str
    certificate_holder_name: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RequirementProfileCreate(BaseModel):
    organization_id: str
    name: str
    required_coverages: Dict[str, Dict[str, int]] = Field(
        default_factory=lambda: {
            "GL": {"each_occurrence": 1000000, "general_aggregate": 2000000},
            "AUTO": {"combined_single_limit": 1000000},
            "WORKERS_COMP": {},
        }
    )
    require_additional_insured: bool = True
    require_waiver_of_subrogation: bool = False
    require_certificate_holder_match: bool = True
    expiring_soon_days: int = 30


class RequirementProfileOut(BaseModel):
    id: str
    organization_id: str
    name: str
    required_coverages: Dict[str, Dict[str, int]]
    require_additional_insured: bool
    require_waiver_of_subrogation: bool
    require_certificate_holder_match: bool
    expiring_soon_days: int
    created_at: datetime

    model_config = {"from_attributes": True}


class VendorCreate(BaseModel):
    organization_id: str
    requirement_profile_id: str
    name: str
    contact_email: str
    agent_email: Optional[str] = None


class VendorOut(BaseModel):
    id: str
    organization_id: str
    requirement_profile_id: str
    name: str
    contact_email: str
    agent_email: Optional[str]
    compliance_status: str
    latest_certificate_id: Optional[str] = None
    earliest_expiration: Optional[date] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class UploadLinkOut(BaseModel):
    token: str
    upload_url: str
    expires_at: datetime


class CertificateOut(BaseModel):
    id: str
    vendor_id: str
    file_name: str
    extractor_used: str
    extracted_data: Dict[str, Any]
    validation_result: Dict[str, Any]
    status: str
    reviewed_by: Optional[str]
    review_notes: Optional[str]
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class CertificateReviewIn(BaseModel):
    """Manual reviewer override or approval for an extracted certificate."""

    status: str = Field(..., pattern="^(compliant|non_compliant|expiring_soon|expired)$")
    reviewed_by: str
    review_notes: Optional[str] = None
    extracted_data: Optional[ACORD25Extraction] = None


class PortalUploadResponse(BaseModel):
    certificate_id: str
    vendor_id: str
    status: str
    extracted_data: ACORD25Extraction
    validation_result: ValidationResult


class ReminderOut(BaseModel):
    id: str
    vendor_id: str
    reason: str
    sent_to: str
    subject: str
    body: str
    delivered: bool
    sent_at: datetime

    model_config = {"from_attributes": True}


class ExpirySweepOut(BaseModel):
    checked: int
    status_updated: int
    reminders_sent: int
    as_of: date
