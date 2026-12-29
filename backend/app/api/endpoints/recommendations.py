from typing import Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.assessment import Assessment
from backend.app.models.directory import DoctorContactListing
from backend.app.models.profile import DoctorProfile
from backend.app.models.appointment import AvailabilitySlot
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.services.recommendation_service import (
    recommendation_service,
    DISEASE_CLASSES_43,
)
from backend.app.services.contact_listings import (
    matches_specialty,
    search_contact_listings,
)

router = APIRouter()


def _parse_database_search_intent(query: Optional[str], db: Session) -> dict:
    parsed = recommendation_service.parse_natural_language_query(query or "")
    matched_specialty = parsed.get("matched_specialty")
    if matched_specialty:
        db_specialties = [
            row[0] for row in db.query(DoctorContactListing.specialist).distinct().all()
            if row[0]
        ]
        parsed["matched_specialty"] = next(
            (
                specialty for specialty in db_specialties
                if matches_specialty(specialty, matched_specialty)
            ),
            matched_specialty,
        )

    unavailable = []
    if parsed.get("matched_mode"):
        unavailable.append("consultation mode")
    if parsed.get("matched_fee_preference"):
        unavailable.append("fee preference")
    if parsed.get("sort_preference"):
        unavailable.append("rating or experience sorting")
    if unavailable:
        parsed["unavailable_preferences"] = unavailable
        parsed["explanation"] += (
            "; database contact listings do not include "
            + ", ".join(unavailable)
            + ", so those preferences were not applied"
        )
    return parsed


def _validate_contact_listing_filters(
    *,
    mode: Optional[str],
    min_rating: Optional[float],
    max_fee: Optional[float],
    sort_by: str,
) -> None:
    if mode or min_rating is not None or max_fee is not None or sort_by != "source_index":
        raise HTTPException(
            status_code=422,
            detail=(
                "Database contact listings support specialty, city, and text search only; "
                "they do not contain consultation modes, ratings, or fees."
            ),
        )


def _validate_payload_pagination(payload: dict) -> tuple[int, int]:
    try:
        page = int(payload.get("page", 1))
        page_size = int(payload.get("page_size", 12))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="page and page_size must be integers.")

    if page < 1 or page_size < 1 or page_size > 100:
        raise HTTPException(
            status_code=422,
            detail="page must be positive and page_size must be between 1 and 100.",
        )
    return page, page_size


@router.get("/specialties/directory")
def get_specialty_directory(db: Session = Depends(get_db)):
    """
    Returns specialty education metadata with doctor counts from database contact listings.
    """
    directory = recommendation_service.get_specialty_directory()
    listings = db.query(DoctorContactListing).all()

    for specialty_item in directory:
        matching = [
            listing for listing in listings
            if matches_specialty(listing.specialist, specialty_item["dataset_specialty"])
        ]
        specialty_item["doctor_count"] = len(matching)
        specialty_item["min_fee"] = None
        specialty_item["max_fee"] = None
        specialty_item["top_cities"] = ["Peshawar"] if matching else []

    return directory

@router.get("/ai-search")
def intelligent_doctor_search_get(
    q: Optional[str] = Query(None, description="Natural language search query for a specialty or Peshawar contact listing"),
    city: Optional[str] = Query(None, description="City filter override"),
    specialty: Optional[str] = Query(None, description="Specialty filter override"),
    mode: Optional[str] = Query(None, description="Consultation mode (Video Consultation / In-Person Clinic Visit)"),
    min_rating: Optional[float] = Query(None, ge=0.0, le=5.0),
    max_fee: Optional[float] = Query(None, ge=0.0),
    sort_by: str = Query("source_index", pattern="^source_index$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """
    Parses a search query, then returns matching doctors from database contact listings only.
    """
    _validate_contact_listing_filters(
        mode=mode,
        min_rating=min_rating,
        max_fee=max_fee,
        sort_by=sort_by,
    )
    parsed = _parse_database_search_intent(q, db)
    effective_specialty = specialty or parsed.get("matched_specialty")
    effective_city = city or parsed.get("matched_city")
    effective_search = parsed.get("extracted_doctor_name")
    if not effective_specialty and not effective_search and q:
        effective_search = q

    results = search_contact_listings(
        db,
        specialty=effective_specialty,
        city=effective_city,
        search=effective_search,
        page=page,
        page_size=page_size,
    )
    results["query"] = q
    results["parsed_intent"] = parsed
    return results

@router.post("/ai-search")
def intelligent_doctor_search_post(
    payload: dict,
    db: Session = Depends(get_db),
):
    """
    POST variant for intelligent AI doctor and specialty search.
    """
    sort_by = payload.get("sort_by", "source_index")
    _validate_contact_listing_filters(
        mode=payload.get("mode"),
        min_rating=payload.get("min_rating"),
        max_fee=payload.get("max_fee"),
        sort_by=sort_by,
    )
    page, page_size = _validate_payload_pagination(payload)
    query = payload.get("q") or payload.get("query")
    parsed = _parse_database_search_intent(query, db)
    specialty = payload.get("specialty") or parsed.get("matched_specialty")
    city = payload.get("city") or parsed.get("matched_city")
    search = parsed.get("extracted_doctor_name")
    if not specialty and not search and query:
        search = query

    results = search_contact_listings(
        db,
        specialty=specialty,
        city=city,
        search=search,
        page=page,
        page_size=page_size,
    )
    results["query"] = query
    results["parsed_intent"] = parsed
    return results


@router.get("/parse-intent")
def parse_search_intent(
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Returns specialty-search intent only; no doctor records are included."""
    parsed = _parse_database_search_intent(q, db)
    return {"parsed_intent": parsed}

@router.get("/filters")
def get_recommendation_filters(db: Session = Depends(get_db)):
    specialties = sorted({
        listing.specialist.strip()
        for listing in db.query(DoctorContactListing.specialist).distinct()
        if listing.specialist and listing.specialist.strip()
    })
    return {
        "cities": ["Peshawar"],
        "specialties": specialties,
        "disease_categories": [
            {"id": idx + 1, "name": name}
            for idx, name in enumerate(DISEASE_CLASSES_43)
        ],
        "consultation_modes": [],
        "fee_tiers": [],
        "total_doctors_count": db.query(DoctorContactListing).count(),
    }

@router.get("/doctors")
def search_and_recommend_doctors(
    condition: Optional[str] = Query(None, description="Clinical condition name or symptom"),
    disease_id: Optional[int] = Query(None, ge=1, le=43, description="1-based disease class index (1 to 43)"),
    specialty: Optional[str] = Query(None, description="Specialty filter"),
    city: Optional[str] = Query(None, description="City filter; current contact listings are for Peshawar"),
    mode: Optional[str] = Query(None, description="Consultation mode (In-Person Clinic Visit / Video Consultation)"),
    min_rating: Optional[float] = Query(None, ge=0.0, le=5.0, description="Minimum doctor rating out of 5"),
    max_fee: Optional[float] = Query(None, ge=0.0, description="Maximum consultation fee in PKR"),
    search: Optional[str] = Query(None, description="Free text search on doctor name, clinic, or qualification"),
    sort_by: str = Query("source_index", pattern="^source_index$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """
    Searches doctors in database contact listings; JSON is used only to map conditions to specialties.
    """
    _validate_contact_listing_filters(
        mode=mode,
        min_rating=min_rating,
        max_fee=max_fee,
        sort_by=sort_by,
    )
    matched_disease_id = disease_id or (
        recommendation_service.resolve_condition_to_disease_id(condition)
        if condition else None
    )
    condition_text = condition
    if not condition_text and matched_disease_id and 1 <= matched_disease_id <= len(DISEASE_CLASSES_43):
        condition_text = DISEASE_CLASSES_43[matched_disease_id - 1]

    parsed = _parse_database_search_intent(condition_text, db)
    results = search_contact_listings(
        db,
        specialty=specialty or parsed.get("matched_specialty"),
        city=city or parsed.get("matched_city"),
        search=search,
        page=page,
        page_size=page_size,
    )
    results["matched_disease"] = condition_text
    results["matched_disease_id"] = matched_disease_id
    return results

@router.get("/for-assessment/{assessment_id}")
def get_recommendations_for_assessment(
    assessment_id: str,
    city: Optional[str] = Query(None, description="Optional city filter (e.g. Lahore, Peshawar, Karachi)"),
    mode: Optional[str] = Query(None),
    sort_by: str = Query("source_index", pattern="^source_index$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(6, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Retrieves personalized doctor recommendations tailored to an assessment's top condition.
    Validates patient access permissions.
    """
    _validate_contact_listing_filters(
        mode=mode,
        min_rating=None,
        max_fee=None,
        sort_by=sort_by,
    )
    assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")

    # Authorization: Patient can only view their own assessment
    if current_user.role == "patient":
        if not current_user.patient_profile or assessment.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=403, detail="Unauthorized access to this assessment.")

    # Emergency escalation check
    if assessment.is_emergency_triggered:
        return {
            "is_emergency": True,
            "emergency_notice": "Emergency condition triggered. Please call 1122 or visit the nearest ER immediately.",
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
            "matched_disease": "EMERGENCY_ESCALATION",
            "matched_disease_id": None,
            "doctors": []
        }

    # Extract top condition from predictions
    top_condition = None
    if assessment.predictions:
        sorted_preds = sorted(assessment.predictions, key=lambda p: p.rank_order)
        top_condition = sorted_preds[0].condition_label

    if not top_condition:
        return {
            "is_emergency": False,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
            "matched_disease": None,
            "matched_disease_id": None,
            "doctors": []
        }

    parsed = _parse_database_search_intent(top_condition, db)
    res = search_contact_listings(
        db,
        specialty=parsed.get("matched_specialty"),
        city=city or parsed.get("matched_city"),
        page=page,
        page_size=page_size,
    )
    res["matched_disease"] = top_condition
    res["matched_disease_id"] = recommendation_service.resolve_condition_to_disease_id(top_condition)
    res["parsed_intent"] = parsed
    res["is_emergency"] = False
    res["assessment_id"] = assessment.id
    res["primary_condition"] = top_condition

    return res

@router.get("/doctors/{doctor_id}")
def get_doctor_details(
    doctor_id: str,
    db: Session = Depends(get_db),
):
    """
    Returns profile data only for a doctor profile stored in the database.
    """
    db_doc = db.query(DoctorProfile).filter(DoctorProfile.id == doctor_id).first()
    if not db_doc:
        db_doc = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == doctor_id).first()
    if not db_doc:
        raise HTTPException(status_code=404, detail="Doctor not found.")

    now = datetime.utcnow()
    db_slots = db.query(AvailabilitySlot).filter(
        AvailabilitySlot.doctor_id == db_doc.id,
        AvailabilitySlot.is_booked == False,
        AvailabilitySlot.start_time >= now
    ).order_by(AvailabilitySlot.start_time.asc()).all()
    slots = [
        {
            "id": slot.id,
            "doctor_id": slot.doctor_id,
            "start_time": slot.start_time.isoformat(),
            "end_time": slot.end_time.isoformat(),
            "mode": slot.mode,
            "is_booked": slot.is_booked
        } for slot in db_slots
    ]

    return {
        "source": "database_registered",
        "qmed_id": db_doc.id,
        "doctor_name": db_doc.full_name,
        "academic_title": "Dr.",
        "primary_specialty": db_doc.primary_specialty,
        "all_specialties": [db_doc.primary_specialty],
        "clinical_department": db_doc.primary_specialty,
        "qualification": None,
        "experience_years": db_doc.experience_years,
        "experience_label": f"{db_doc.experience_years} Years",
        "city": db_doc.city,
        "province": None,
        "primary_hospital_or_clinic": db_doc.clinic_address,
        "all_hospitals_or_clinics": [db_doc.clinic_address] if db_doc.clinic_address else [],
        "fee_pkr": db_doc.consultation_fee,
        "fee_formatted": f"Rs. {int(db_doc.consultation_fee):,}",
        "fee_tier": None,
        "rating_out_of_5": None,
        "reviews_count": None,
        "satisfaction_percentage": None,
        "pmdc_verified": db_doc.verification_status == "approved",
        "pmdc_status_label": "PMDC Verified" if db_doc.verification_status == "approved" else "Under Review",
        "consultation_modes": db_doc.consultation_modes,
        "conditions_treated": [],
        "disease_list_ids": [],
        "qmed_recommendation_score": None,
        "qmed_search_summary": db_doc.bio,
        "primary_profile_url": None,
        "all_profile_urls": [],
        "source_platforms": ["DocRabta_AI Platform"],
        "available_slots": slots,
        "has_live_booking": len(slots) > 0,
        "booking_doctor_id": db_doc.id,
    }
