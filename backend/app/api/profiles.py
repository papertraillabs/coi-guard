"""Organization and insurance requirement profile routes."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entities import Organization, RequirementProfile
from app.schemas.api import (
    OrganizationCreate,
    OrganizationOut,
    RequirementProfileCreate,
    RequirementProfileOut,
)

router = APIRouter(prefix="/api", tags=["profiles"])


@router.post("/organizations", response_model=OrganizationOut, status_code=201)
def create_organization(payload: OrganizationCreate, db: Session = Depends(get_db)):
    org = Organization(**payload.model_dump())
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


@router.get("/organizations", response_model=List[OrganizationOut])
def list_organizations(db: Session = Depends(get_db)):
    return db.query(Organization).order_by(Organization.created_at.desc()).all()


@router.post("/profiles", response_model=RequirementProfileOut, status_code=201)
def create_profile(payload: RequirementProfileCreate, db: Session = Depends(get_db)):
    org = db.get(Organization, payload.organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    profile = RequirementProfile(**payload.model_dump())
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


@router.get("/profiles", response_model=List[RequirementProfileOut])
def list_profiles(db: Session = Depends(get_db)):
    return db.query(RequirementProfile).order_by(RequirementProfile.created_at.desc()).all()
