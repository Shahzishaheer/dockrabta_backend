import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.api.endpoints.appointments import resolve_doctor_profile
from backend.app.api.endpoints.recommendations import (
    get_doctor_details,
    intelligent_doctor_search_post,
    parse_search_intent,
    search_and_recommend_doctors,
)
from backend.app.models import Base
from backend.app.models.directory import DoctorContactListing


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_recommendations_return_database_contact_listings_only(db_session):
    db_session.add(
        DoctorContactListing(
            source_index=999001,
            doctor_name="Dr Database Cardiologist",
            specialist="Cardiologist",
            address="Clinic, Peshawar",
            phone_number="03001234567",
        )
    )
    db_session.commit()

    intent = parse_search_intent(q="heart doctor in Peshawar", db=db_session)
    assert intent["parsed_intent"]["matched_specialty"] == "Cardiologist"

    result = search_and_recommend_doctors(
        condition=None,
        disease_id=None,
        specialty="Cardiology",
        city="Peshawar",
        mode=None,
        min_rating=None,
        max_fee=None,
        search=None,
        sort_by="source_index",
        page=1,
        page_size=12,
        db=db_session,
    )

    assert result["total"] == 1
    assert result["doctors"] == [{
        "source_index": 999001,
        "doctor_name": "Dr Database Cardiologist",
        "specialist": "Cardiologist",
        "address": "Clinic, Peshawar",
        "phone_number": "03001234567",
    }]
    assert "rating_out_of_5" not in result["doctors"][0]
    assert "qmed_id" not in result["doctors"][0]


def test_json_doctor_id_cannot_be_loaded_or_booked(db_session):
    with pytest.raises(HTTPException) as details_error:
        get_doctor_details("QMED-DOC-0001", db=db_session)
    assert details_error.value.status_code == 404

    with pytest.raises(HTTPException) as booking_error:
        resolve_doctor_profile(db_session, "QMED-DOC-0001")
    assert booking_error.value.status_code == 404


@pytest.mark.parametrize("pagination", [
    {"page": "not-a-number"},
    {"page_size": 101},
])
def test_ai_search_rejects_invalid_pagination(db_session, pagination):
    with pytest.raises(HTTPException) as error:
        intelligent_doctor_search_post(payload=pagination, db=db_session)
    assert error.value.status_code == 422
