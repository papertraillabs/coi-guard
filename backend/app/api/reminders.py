"""Reminder audit log and manual expiry-sweep trigger routes."""

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import ReminderLog
from app.schemas.api import ExpirySweepOut, ReminderOut
from app.services.scheduler import run_expiry_sweep

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


@router.get("", response_model=List[ReminderOut])
def list_reminders(db: Session = Depends(get_db)):
    return db.query(ReminderLog).order_by(ReminderLog.sent_at.desc()).limit(100).all()


@router.post("/run-expiry-check", response_model=ExpirySweepOut)
def trigger_expiry_check(
    as_of: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Run the expiry evaluation & reminder sweep immediately."""
    return run_expiry_sweep(db, today=as_of)
