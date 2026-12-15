import pytest
import uuid
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.services.recommendation_service import (
    recommendation_service,
    DISEASE_CLASSES_43,
    CLASS_NAME_TO_ID
)

def test_recommendation_service_initialization():
    """Verify JSON loads successfully, has 3,918 records and valid metadata."""
    assert recommendation_service.is_loaded is True
    assert len(recommendation_service.doctors) == 3918
    assert len(recommendation_service.unique_cities) == 28
    assert len(recommendation_service.unique_specialties) == 15
    assert len(recommendation_service.doctors_by_id) == 3918

    # Doctor IDs are intact
    assert "QMED-DOC-0001" in recommendation_service.doctors_by_id
    assert "QMED-DOC-3918" in recommendation_service.doctors_by_id

    doc1 = recommendation_service.doctors_by_id["QMED-DOC-0001"]
    assert doc1["doctor_name"] == "Dr. Syed Mujahid Hussain"
    assert doc1["primary_specialty"] == "Dermatologist"
    assert doc1["city"] == "Peshawar"
    assert doc1["fee_pkr"] == 1500
    assert doc1["rating_out_of_5"] == 4.9

def test_disease_resolution_and_matching():
    """Verify disease matching against the 43 classes."""
    # Direct class name matches
    assert recommendation_service.resolve_condition_to_disease_id("Acne") == 2
    assert recommendation_service.resolve_condition_to_disease_id("Migraine") == 33
    assert recommendation_service.resolve_condition_to_disease_id("Urinary Tract Infection") == 41
    assert recommendation_service.resolve_condition_to_disease_id("Common Cold") == 11

    # Clinical synonyms
    assert recommendation_service.resolve_condition_to_disease_id("uti") == 41
    assert recommendation_service.resolve_condition_to_disease_id("flu") == 11
    assert recommendation_service.resolve_condition_to_disease_id("headache") == 33

    # Unknown disease
    assert recommendation_service.resolve_condition_to_disease_id("NonExistentDisease99") is None

def test_recommendations_filtering_and_ranking():
    """Verify filtering across cities, specialties, and sorting."""
    # 1. Condition: Acne
    recs_acne = recommendation_service.recommend_doctors(condition="Acne", page_size=10)
    assert recs_acne["total"] > 0
    assert recs_acne["matched_disease"] == "Acne"
    assert recs_acne["matched_disease_id"] == 2
    # Verify all returned doctors treat Acne (disease_id 2 in disease_list_ids)
    for doc in recs_acne["doctors"]:
        assert 2 in doc["disease_list_ids"]

    # 2. City filter: Peshawar
    recs_pesh = recommendation_service.recommend_doctors(city="Peshawar", page_size=10)
    assert recs_pesh["total"] > 0
    for doc in recs_pesh["doctors"]:
        assert doc["city"] == "Peshawar"

    # 3. City filter: Karachi
    recs_khi = recommendation_service.recommend_doctors(city="Karachi", page_size=10)
    assert recs_khi["total"] > 0
    for doc in recs_khi["doctors"]:
        assert doc["city"] == "Karachi"

    # 4. Multi-filter: Condition + City + Specialty
    recs_combo = recommendation_service.recommend_doctors(
        condition="Acne",
        city="Lahore",
        specialty="Dermatologist",
        page_size=5
    )
    assert recs_combo["total"] > 0
    for doc in recs_combo["doctors"]:
        assert doc["city"] == "Lahore"
        assert doc["primary_specialty"] == "Dermatologist"
        assert 2 in doc["disease_list_ids"]

    # 5. Sorting check: Score descending
    recs_sorted = recommendation_service.recommend_doctors(condition="Migraine", sort_by="score", page_size=5)
    scores = [d["qmed_recommendation_score"] for d in recs_sorted["doctors"]]
    assert scores == sorted(scores, reverse=True)

    # 6. Sorting check: Fee low to high
    recs_fee = recommendation_service.recommend_doctors(condition="Common Cold", sort_by="fee_low", page_size=5)
    fees = [d["fee_pkr"] for d in recs_fee["doctors"]]
    assert fees == sorted(fees)

    # 7. Canonical model specialty matches legacy doctor directory labels
    recs_dermatology = recommendation_service.recommend_doctors(
        specialty="Dermatology",
        page_size=5,
    )
    assert recs_dermatology["total"] > 0
    assert all(
        "dermatologist" in doc["primary_specialty"].lower()
        for doc in recs_dermatology["doctors"]
    )

def test_recommendation_api_endpoints():
    """Verify HTTP API endpoints using TestClient."""
    with TestClient(app) as client:
        # 1. Filters endpoint
        r_filters = client.get("/api/v1/recommendations/filters")
        assert r_filters.status_code == 200
        f_data = r_filters.json()
        r_directory = client.get("/api/v1/specialists/contact-listings")
        assert r_directory.status_code == 200
        listings = r_directory.json()
        assert f_data["cities"] == ["Peshawar"]
        assert f_data["specialties"] == sorted({doc["specialist"] for doc in listings})
        assert len(f_data["disease_categories"]) == 43
        assert f_data["total_doctors_count"] == len(listings)

        # 2. Doctor searches expose only records from the contact-listings database table.
        r_docs = client.get("/api/v1/recommendations/doctors?city=Peshawar")
        assert r_docs.status_code == 200
        d_data = r_docs.json()
        assert d_data["total"] == len(listings)
        listing_indexes = {doc["source_index"] for doc in listings}
        assert all(doc["source_index"] in listing_indexes for doc in d_data["doctors"])
        assert all("qmed_id" not in doc and "rating_out_of_5" not in doc for doc in d_data["doctors"])

        # 3. Static JSON doctor IDs are not profile records.
        r_single = client.get("/api/v1/recommendations/doctors/QMED-DOC-0001")
        assert r_single.status_code == 404

        # 4. Unknown doctor ID returns 404
        r_not_found = client.get("/api/v1/recommendations/doctors/QMED-DOC-NONEXISTENT")
        assert r_not_found.status_code == 404

def test_recommendations_for_patient_assessment():
    """Verify tailored recommendations for an actual patient assessment."""
    with TestClient(app) as client:
        # Create a patient
        uid = uuid.uuid4().hex[:6]
        p_email = f"patient.rec.{uid}@test.com"
        r_reg = client.post("/api/v1/auth/register", json={
            "email": p_email,
            "password": "Password@123",
            "role": "patient",
            "full_name": "Tariq Patient",
            "city": "Lahore"
        })
        assert r_reg.status_code == 200
        token = r_reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Submit symptom assessment
        r_ass = client.post("/api/v1/assessments/", headers=headers, json={
            "raw_symptoms_text": "I have severe throbbing headache on one side of my head with nausea and sensitivity to light",
            "duration_days": 3,
            "severity": "severe",
            "consent_acknowledged": True
        })
        assert r_ass.status_code == 200
        ass_data = r_ass.json()
        ass_id = ass_data["id"]
        assert ass_data["urgency"] == "needs_medical_attention"
        assert ass_data["model_version"] == "legacy-rule-router"

        r_ass_detail = client.get(f"/api/v1/assessments/{ass_id}", headers=headers)
        assert r_ass_detail.status_code == 200
        assert r_ass_detail.json()["model_version"] == "legacy-rule-router"
        assert r_ass_detail.json()["urgency"] == "needs_medical_attention"

        # Fetch recommendations for this assessment
        r_rec = client.get(f"/api/v1/recommendations/for-assessment/{ass_id}", headers=headers)
        assert r_rec.status_code == 200
        rec_data = r_rec.json()
        assert rec_data["is_emergency"] is False
        assert rec_data["assessment_id"] == ass_id
        assert all(
            "source_index" in doctor
            and "qmed_id" not in doctor
            and "rating_out_of_5" not in doctor
            for doctor in rec_data["doctors"]
        )
