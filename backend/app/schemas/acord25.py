"""Pydantic schemas for ACORD 25 extraction and compliance validation."""

from datetime import date
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

PolicyType = Literal["GL", "AUTO", "UMBRELLA", "WORKERS_COMP", "CARGO", "OTHER"]
CheckStatus = Literal["pass", "fail", "warn"]
OverallStatus = Literal["compliant", "expiring_soon", "non_compliant", "expired"]


class ExtractedPolicy(BaseModel):
    """Single insurance coverage block extracted from an ACORD 25 certificate."""

    policy_type: PolicyType
    insurer_name: Optional[str] = None
    policy_number: Optional[str] = None
    effective_date: Optional[date] = None
    expiration_date: Optional[date] = None
    additional_insured_checked: bool = False
    subrogation_waived_checked: bool = False
    limits: Dict[str, int] = Field(default_factory=dict)


class ACORD25Extraction(BaseModel):
    """Structured representation of an ACORD 25 Certificate of Liability Insurance."""

    insured_name: Optional[str] = None
    producer_name: Optional[str] = None
    producer_email: Optional[str] = None
    certificate_holder: Optional[str] = None
    certificate_date: Optional[date] = None
    description_of_operations: Optional[str] = None
    policies: List[ExtractedPolicy] = Field(default_factory=list)
    low_confidence_fields: List[str] = Field(default_factory=list)


class ValidationCheck(BaseModel):
    """Individual rule check outcome displayed in the compliance review queue."""

    code: str
    label: str
    status: CheckStatus
    message: str


class ValidationResult(BaseModel):
    """Aggregate deterministic compliance evaluation for a single certificate."""

    overall_status: OverallStatus
    checks: List[ValidationCheck] = Field(default_factory=list)
    earliest_expiration: Optional[date] = None
