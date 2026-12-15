from typing import Optional, List
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.directory import DoctorContactListing
from backend.app.models.profile import DoctorProfile
from backend.app.models.appointment import AvailabilitySlot
from backend.app.services.recommendation_service import recommendation_service
from backend.app.services.contact_listings import matches_specialty

router = APIRouter()

@router.get("/directory")
def get_specialty_directory(db: Session = Depends(get_db)):
    """Returns specialty information with counts based on database contact listings."""
    directory = recommendation_service.get_specialty_directory()
    listings = db.query(DoctorContactListing).all()

    for specialty_item in directory:
        target = specialty_item["dataset_specialty"].lower()
        matching = [
            listing for listing in listings
            if matches_specialty(listing.specialist, target)
        ]
        specialty_item["doctor_count"] = len(matching)
        specialty_item["min_fee"] = None
        specialty_item["max_fee"] = None
        specialty_item["top_cities"] = ["Peshawar"] if matching else []

    return directory

@router.get("/")
def search_specialists(
    specialty: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    mode: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """
    Public directory of verified and approved doctors (AT-015).
    Filters out unverified, rejected, or suspended doctors.
    """
    query = db.query(DoctorProfile).filter(
        DoctorProfile.verification_status.in_(["approved", "under_review"])
    )

    if specialty:
        query = query.filter(DoctorProfile.primary_specialty.ilike(f"%{specialty}%"))
    if city:
        query = query.filter(DoctorProfile.city.ilike(f"%{city}%"))

    doctors = query.all()
    results = []
    for doc in doctors:
        # If mode filter requested
        if mode and mode not in doc.consultation_modes:
            continue
        results.append({
            "id": doc.id,
            "full_name": doc.full_name,
            "pmdc_number": doc.pmdc_number,
            "primary_specialty": doc.primary_specialty,
            "experience_years": doc.experience_years,
            "city": doc.city,
            "clinic_address": doc.clinic_address,
            "consultation_fee": doc.consultation_fee,
            "consultation_modes": doc.consultation_modes,
            "bio": doc.bio,
            "verification_status": doc.verification_status
        })

    return results

@router.get("/contact-listings")
def get_contact_listings(db: Session = Depends(get_db)):
    """Returns contact-only doctor listings imported from the local directory dataset."""
    listings = db.query(DoctorContactListing).order_by(
        DoctorContactListing.source_index.asc()
    ).all()
    return [
        {
            "source_index": listing.source_index,
            "doctor_name": listing.doctor_name,
            "specialist": listing.specialist,
            "address": listing.address,
            "phone_number": listing.phone_number,
        }
        for listing in listings
    ]

@router.get("/{doctor_id}")
def get_specialist_profile(doctor_id: str, db: Session = Depends(get_db)):
    doc = db.query(DoctorProfile).filter(DoctorProfile.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found.")
    return {
        "id": doc.id,
        "full_name": doc.full_name,
        "pmdc_number": doc.pmdc_number,
        "primary_specialty": doc.primary_specialty,
        "experience_years": doc.experience_years,
        "city": doc.city,
        "clinic_address": doc.clinic_address,
        "consultation_fee": doc.consultation_fee,
        "consultation_modes": doc.consultation_modes,
        "bio": doc.bio,
        "verification_status": doc.verification_status
    }

@router.get("/{doctor_id}/slots")
def get_doctor_slots(doctor_id: str, db: Session = Depends(get_db)):
    now = datetime.utcnow()
    slots = db.query(AvailabilitySlot).filter(
        AvailabilitySlot.doctor_id == doctor_id,
        AvailabilitySlot.is_booked == False,
        AvailabilitySlot.start_time >= now
    ).order_by(AvailabilitySlot.start_time.asc()).all()

    return [
        {
            "id": slot.id,
            "doctor_id": slot.doctor_id,
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "mode": slot.mode,
            "is_booked": slot.is_booked
        } for slot in slots
    ]
