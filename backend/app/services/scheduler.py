"""Daily certificate expiry evaluation and automated reminder sweep."""

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.entities import Certificate, ReminderLog, Vendor
from app.schemas.acord25 import ACORD25Extraction
from app.schemas.api import ExpirySweepOut
from app.services.notifier import dispatch_vendor_reminder
from app.services.validator import validate_certificate

logger = logging.getLogger(__name__)


def _recent_reminder_exists(
    db: Session, vendor_id: str, reason: str, cutoff: datetime
) -> bool:
    logs = (
        db.query(ReminderLog)
        .filter(ReminderLog.vendor_id == vendor_id, ReminderLog.reason == reason)
        .order_by(ReminderLog.sent_at.desc())
        .limit(5)
        .all()
    )
    for row in logs:
        sent_at = row.sent_at
        if sent_at.tzinfo is None:
            sent_at = sent_at.replace(tzinfo=timezone.utc)
        if sent_at >= cutoff:
            return True
    return False


def run_expiry_sweep(
    db: Session,
    *,
    today: Optional[date] = None,
    cooldown_days: Optional[int] = None,
) -> ExpirySweepOut:
    """Re-evaluate all vendors' latest certificates and dispatch non-duplicate reminders."""
    ref_date = today or date.today()
    cooldown = settings.reminder_cooldown_days if cooldown_days is None else cooldown_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=cooldown)

    vendors = db.query(Vendor).all()
    checked = 0
    status_updated = 0
    reminders_sent = 0

    for vendor in vendors:
        checked += 1
        latest_cert = (
            db.query(Certificate)
            .filter(Certificate.vendor_id == vendor.id)
            .order_by(Certificate.uploaded_at.desc())
            .first()
        )

        if latest_cert is not None:
            extraction = ACORD25Extraction.model_validate(latest_cert.extracted_data)
            # Preserve purely manual approvals when no policy rows exist to re-date.
            if not (latest_cert.reviewed_by and not extraction.policies):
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
                    today=ref_date,
                )
                latest_cert.validation_result = validation.model_dump(mode="json")
                if latest_cert.status != validation.overall_status:
                    latest_cert.status = validation.overall_status
                if vendor.compliance_status != validation.overall_status:
                    vendor.compliance_status = validation.overall_status
                    status_updated += 1
                db.commit()

        if vendor.compliance_status in ("expiring_soon", "expired", "non_compliant"):
            if not _recent_reminder_exists(db, vendor.id, vendor.compliance_status, cutoff):
                dispatch_vendor_reminder(db, vendor)
                reminders_sent += 1

    return ExpirySweepOut(
        checked=checked,
        status_updated=status_updated,
        reminders_sent=reminders_sent,
        as_of=ref_date,
    )


async def periodic_expiry_loop(stop_event: asyncio.Event) -> None:
    """Background loop running daily expiry checks while the FastAPI app is alive."""
    initial_delay = min(5, settings.expiry_check_interval_seconds)
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=initial_delay)
        return
    except asyncio.TimeoutError:
        pass

    while not stop_event.is_set():
        db = SessionLocal()
        try:
            summary = run_expiry_sweep(db)
            logger.info(
                "Expiry sweep complete: checked=%d updated=%d reminders_sent=%d",
                summary.checked,
                summary.status_updated,
                summary.reminders_sent,
            )
        except Exception:
            logger.exception("Scheduled expiry sweep failed")
        finally:
            db.close()

        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.expiry_check_interval_seconds
            )
        except asyncio.TimeoutError:
            continue
