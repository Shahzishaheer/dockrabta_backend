import re
from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models.directory import DoctorContactListing


SPECIALTY_TERMS = {
    "cardiology": ("cardiology", "cardiologist", "heart"),
    "dermatology": ("dermatology", "dermatologist", "skin"),
    "orthopedics": ("orthopedics", "orthopedic", "orthopaedic", "bone"),
    "neurology": ("neurology", "neurologist", "brain"),
    "ophthalmology": ("ophthalmology", "ophthalmologist", "eye"),
    "gynecology": ("gynecology", "gynecologist", "obstetric", "women"),
    "pediatrics": ("pediatrics", "pediatric", "child"),
    "gastroenterology": ("gastroenterology", "gastroenterologist", "stomach"),
    "urology": ("urology", "urologist"),
    "psychiatry": ("psychiatry", "psychiatrist", "mental"),
}


def _normalize_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def matches_specialty(listing_specialty: str, requested_specialty: Optional[str]) -> bool:
    if not requested_specialty:
        return True

    listed = _normalize_text(listing_specialty)
    requested = _normalize_text(requested_specialty)
    if requested in listed or listed in requested:
        return True

    for terms in SPECIALTY_TERMS.values():
        normalized_terms = tuple(_normalize_text(term) for term in terms)
        if any(term in requested for term in normalized_terms):
            return any(term in listed for term in normalized_terms)

    return False


def serialize_contact_listing(listing: DoctorContactListing) -> dict:
    return {
        "source_index": listing.source_index,
        "doctor_name": listing.doctor_name,
        "specialist": listing.specialist,
        "address": listing.address,
        "phone_number": listing.phone_number,
    }


def search_contact_listings(
    db: Session,
    *,
    specialty: Optional[str] = None,
    city: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 12,
) -> dict:
    listings = db.query(DoctorContactListing).order_by(
        DoctorContactListing.source_index.asc()
    ).all()

    if city and city.strip().lower() != "peshawar":
        listings = []
    if specialty:
        listings = [
            listing for listing in listings
            if matches_specialty(listing.specialist, specialty)
        ]
    if search:
        search_text = search.strip().lower()
        listings = [
            listing for listing in listings
            if any(
                search_text in value.lower()
                for value in (
                    listing.doctor_name,
                    listing.specialist,
                    listing.address,
                    listing.phone_number,
                )
            )
        ]

    total = len(listings)
    total_pages = (total + page_size - 1) // page_size if total else 0
    current_page = min(page, total_pages) if total_pages else 1
    start = (current_page - 1) * page_size
    return {
        "total": total,
        "page": current_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "doctors": [
            serialize_contact_listing(listing)
            for listing in listings[start:start + page_size]
        ],
    }
