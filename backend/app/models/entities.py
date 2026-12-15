"""SQLAlchemy ORM models for COI Guard."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Organization(Base):
    """Tenant organization defining expected Certificate Holder identity."""

    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    certificate_holder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    profiles: Mapped[List["RequirementProfile"]] = relationship(back_populates="organization")
    vendors: Mapped[List["Vendor"]] = relationship(back_populates="organization")


class RequirementProfile(Base):
    """Reusable insurance compliance template (e.g., Standard Subcontractor, Freight Carrier)."""

    __tablename__ = "requirement_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Mapping of policy type -> minimum limits, e.g.:
    # {"GL": {"each_occurrence": 1000000, "general_aggregate": 2000000}, "WORKERS_COMP": {}}
    required_coverages: Mapped[Dict[str, Dict[str, int]]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    require_additional_insured: Mapped[bool] = mapped_column(Boolean, default=True)
    require_waiver_of_subrogation: Mapped[bool] = mapped_column(Boolean, default=False)
    require_certificate_holder_match: Mapped[bool] = mapped_column(Boolean, default=True)
    expiring_soon_days: Mapped[int] = mapped_column(Integer, default=30)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    organization: Mapped["Organization"] = relationship(back_populates="profiles")
    vendors: Mapped[List["Vendor"]] = relationship(back_populates="profile")


class Vendor(Base):
    """External subcontractor, supplier, or carrier tracked for COI compliance."""

    __tablename__ = "vendors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False)
    requirement_profile_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_profiles.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False)
    agent_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    compliance_status: Mapped[str] = mapped_column(
        String(32), default="missing"
    )  # missing | pending_review | compliant | non_compliant | expiring_soon | expired
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    organization: Mapped["Organization"] = relationship(back_populates="vendors")
    profile: Mapped["RequirementProfile"] = relationship(back_populates="vendors")
    upload_tokens: Mapped[List["UploadToken"]] = relationship(back_populates="vendor")
    certificates: Mapped[List["Certificate"]] = relationship(back_populates="vendor")
    reminders: Mapped[List["ReminderLog"]] = relationship(back_populates="vendor")


class UploadToken(Base):
    """Passwordless magic-link token allowing external vendors to upload a COI."""

    __tablename__ = "upload_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default=_new_uuid)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    vendor: Mapped["Vendor"] = relationship(back_populates="upload_tokens")


class Certificate(Base):
    """Uploaded COI PDF with extracted ACORD 25 payload and validation outcome."""

    __tablename__ = "certificates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id"), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    extractor_used: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_data: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    validation_result: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(32), default="pending_review"
    )  # pending_review | compliant | non_compliant | expiring_soon | expired
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    vendor: Mapped["Vendor"] = relationship(back_populates="certificates")


class ReminderLog(Base):
    """Audit log of automated or manual compliance chasing notifications."""

    __tablename__ = "reminder_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    vendor_id: Mapped[str] = mapped_column(ForeignKey("vendors.id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    sent_to: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    vendor: Mapped["Vendor"] = relationship(back_populates="reminders")
