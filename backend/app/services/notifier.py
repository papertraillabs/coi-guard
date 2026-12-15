"""Automated compliance reminder email builder and SMTP dispatcher."""

import logging
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import List

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import Certificate, ReminderLog, UploadToken, Vendor
from app.schemas.acord25 import ValidationCheck, ValidationResult
from app.schemas.api import UploadLinkOut

logger = logging.getLogger(__name__)


def issue_upload_link(db: Session, vendor_id: str, ttl_days: int = 14) -> UploadLinkOut:
    """Create a passwordless upload token and return its portal URL."""
    expires_at = datetime.now(timezone.utc) + timedelta(days=ttl_days)
    token_row = UploadToken(vendor_id=vendor_id, expires_at=expires_at)
    db.add(token_row)
    db.commit()
    db.refresh(token_row)
    base = settings.public_base_url.rstrip("/")
    return UploadLinkOut(
        token=token_row.token,
        upload_url=f"{base}/portal/{token_row.token}",
        expires_at=token_row.expires_at,
    )


def build_fix_request_body(
    vendor_name: str,
    upload_url: str,
    failed_checks: List[ValidationCheck],
) -> str:
    """Compose a clear, actionable email telling a vendor exactly what to fix."""
    issues = (
        "\n".join(f"- {c.label}: {c.message}" for c in failed_checks)
        or "- Updated COI required."
    )
    return (
        f"Hi {vendor_name} team,\n\n"
        "We reviewed your Certificate of Insurance (ACORD 25) and need an update before "
        "work or dispatch can proceed:\n\n"
        f"{issues}\n\n"
        "Upload your updated PDF directly (no login required):\n"
        f"{upload_url}\n\n"
        "Thank you!"
    )


def send_and_log_reminder(
    db: Session,
    *,
    vendor: Vendor,
    reason: str,
    subject: str,
    body: str,
) -> ReminderLog:
    """Send reminder via SMTP if configured, otherwise log locally for dry-run inspection."""
    recipients = [vendor.contact_email]
    if vendor.agent_email:
        recipients.append(vendor.agent_email)

    delivered = False
    if settings.smtp_host:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from
        msg["To"] = ", ".join(recipients)
        msg.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_user and settings.smtp_password:
                server.starttls()
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        delivered = True
    else:
        logger.info("[DRY-RUN REMINDER] to=%s subject=%s\n%s", recipients, subject, body)

    log = ReminderLog(
        vendor_id=vendor.id,
        reason=reason,
        sent_to=", ".join(recipients),
        subject=subject,
        body=body,
        delivered=delivered,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def dispatch_vendor_reminder(db: Session, vendor: Vendor) -> ReminderLog:
    """Issue a fresh magic upload link and send/log a compliance reminder for a vendor."""
    link = issue_upload_link(db, vendor.id)
    latest_cert = (
        db.query(Certificate)
        .filter(Certificate.vendor_id == vendor.id)
        .order_by(Certificate.uploaded_at.desc())
        .first()
    )

    failed_checks: List[ValidationCheck] = []
    if latest_cert and latest_cert.validation_result:
        parsed = ValidationResult.model_validate(latest_cert.validation_result)
        failed_checks = [c for c in parsed.checks if c.status in ("fail", "warn")]

    body = build_fix_request_body(vendor.name, link.upload_url, failed_checks)
    subject = f"Action Required: Certificate of Insurance Update for {vendor.name}"
    return send_and_log_reminder(
        db,
        vendor=vendor,
        reason=vendor.compliance_status,
        subject=subject,
        body=body,
    )
