import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database import SessionLocal
from backend.app.models.appointment import AvailabilitySlot

from fastapi.testclient import TestClient
from backend.app.main import app

def test_health_endpoints():
    with TestClient(app) as client:
        r1 = client.get("/api/v1/health/live")
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"

        r2 = client.get("/api/v1/health/ready")
        assert r2.status_code == 200
        assert r2.json()["database"] == "connected"
        assert r2.json()["specialty_intent_engine"] == "loaded"
        assert r2.json()["doctor_directory_source"] == "database_contact_listings"

def test_auth_and_patient_workflow():
    with TestClient(app) as client:
        # 1. Register Patient
        email = f"patient.test.{id(object())}@test.com"
        r_reg = client.post("/api/v1/auth/register", json={
            "email": email,
            "password": "Password@123",
            "role": "patient",
            "full_name": "Test Patient",
            "city": "Lahore"
        })
        assert r_reg.status_code == 200
        token = r_reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Verify Profile
        r_prof = client.get("/api/v1/patient/profile", headers=headers)
        assert r_prof.status_code == 200
        assert r_prof.json()["full_name"] == "Test Patient"

        # 3. Submit Emergency Assessment (AT-010)
        r_emg = client.post("/api/v1/assessments/", headers=headers, json={
            "raw_symptoms_text": "Severe crushing chest pain radiating to my left arm",
            "severity": "severe"
        })
        assert r_emg.status_code == 200
        res_emg = r_emg.json()
        assert res_emg["is_emergency_triggered"] is True
        assert "Emergency Medicine" in res_emg["recommended_specialty"]

        # 4. Submit Standard Assessment (AT-011, AT-014)
        r_std = client.post("/api/v1/assessments/", headers=headers, json={
            "raw_symptoms_text": "fever chills fatigue headache for 3 days",
            "severity": "moderate"
        })
        assert r_std.status_code == 200
        res_std = r_std.json()
        assert res_std["is_emergency_triggered"] is False
        assert len(res_std["candidates"]) > 0
        assert res_std["explanation"]["explainer_type"] in ["Clinical_NLP_Attribution", "Deterministic_Safety_Gate"]
        assert res_std["explanation"]["computation_latency_ms"] >= 0

        # 5. Search Specialists (AT-015)
        r_specs = client.get("/api/v1/specialists/")
        assert r_specs.status_code == 200
        specs = r_specs.json()
        assert len(specs) > 0

        # 6. Fetch Slots and Book Appointment (AT-016)
        doctor_id = specs[0]["id"]
        r_slots = client.get(f"/api/v1/specialists/{doctor_id}/slots")
        slots = r_slots.json() if r_slots.status_code == 200 else []
        if not slots:
            from datetime import datetime, timedelta
            import uuid
            db = SessionLocal()
            try:
                new_slot = AvailabilitySlot(
                    id=str(uuid.uuid4()),
                    doctor_id=doctor_id,
                    start_time=datetime.utcnow() + timedelta(days=10, hours=10),
                    end_time=datetime.utcnow() + timedelta(days=10, hours=11),
                    mode="video",
                    is_booked=False
                )
                db.add(new_slot)
                db.commit()
            finally:
                db.close()
            r_slots = client.get(f"/api/v1/specialists/{doctor_id}/slots")
            slots = r_slots.json()

        assert doctor_id is not None, "At least one doctor must have available slots"
        assert len(slots) > 0
        slot_id = slots[0]["id"]

        r_book = client.post("/api/v1/appointments/", headers=headers, json={
            "doctor_id": doctor_id,
            "slot_id": slot_id,
            "appointment_mode": "video",
            "reason_for_visit": "Consultation for fever and headache"
        })
        assert r_book.status_code == 200
        appt = r_book.json()
        assert appt["status"] == "confirmed"
        assert "https://meet.jit.si/" in appt["meeting_link"]

        # 7. Test Concurrency: Duplicate Booking of same slot must be rejected (AT-016)
        r_double_book = client.post("/api/v1/appointments/", headers=headers, json={
            "doctor_id": doctor_id,
            "slot_id": slot_id,
            "appointment_mode": "video",
            "reason_for_visit": "Attempting double booking"
        })
        assert r_double_book.status_code == 409

def test_admin_and_doctor_isolation():
    with TestClient(app) as client:
        # Admin Login
        r_admin = client.post("/api/v1/auth/login", json={
            "email": "admin@qmedai.com",
            "password": "Admin@123456"
        })
        assert r_admin.status_code == 200
        admin_token = r_admin.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # Admin view AI models
        r_ai = client.get("/api/v1/admin/ai-models", headers=admin_headers)
        assert r_ai.status_code == 200
        r_directory = client.get("/api/v1/recommendations/filters")
        assert r_directory.status_code == 200
        assert (
            r_ai.json()["recommendation_engine"]["total_doctors"]
            == r_directory.json()["total_doctors_count"]
        )
        assert r_ai.json()["recommendation_engine"]["is_loaded"] is True

        # Patient attempting admin route must receive 403 Forbidden (AT-029)
        email = f"patient.leak.{id(object())}@test.com"
        r_p = client.post("/api/v1/auth/register", json={
            "email": email,
            "password": "Password@123",
            "role": "patient",
            "full_name": "Tamper Patient"
        })
        p_headers = {"Authorization": f"Bearer {r_p.json()['access_token']}"}
        r_forbidden = client.get("/api/v1/admin/users", headers=p_headers)
        assert r_forbidden.status_code == 403

def test_internal_appointment_request_workflow():
    """Verify internal appointment request flow for doctors without published digital slots."""
    with TestClient(app) as client:
        # 1. Register a doctor
        doc_email = f"dr.internal.{id(object())}@test.com"
        r_doc_reg = client.post("/api/v1/auth/register", json={
            "email": doc_email,
            "password": "Password@123",
            "role": "doctor",
            "full_name": "Dr. Tariq RequestTest",
            "pmdc_number": f"REQ-{id(object()) % 100000}",
            "specialty": "Cardiology",
            "qualification": "MBBS, FCPS Cardiology",
            "experience_years": 12,
            "clinic_address": "Punjab Institute of Cardiology, Lahore",
            "city": "Lahore",
            "consultation_fee": 3000
        })
        assert r_doc_reg.status_code == 200
        doc_token = r_doc_reg.json()["access_token"]
        doc_headers = {"Authorization": f"Bearer {doc_token}"}

        # Get doctor's profile ID
        r_doc_profile = client.get("/api/v1/doctor/profile", headers=doc_headers)
        assert r_doc_profile.status_code == 200
        doctor_profile_id = r_doc_profile.json()["id"]

        # 2. Register a patient
        patient_email = f"patient.req.{id(object())}@test.com"
        r_pat_reg = client.post("/api/v1/auth/register", json={
            "email": patient_email,
            "password": "Password@123",
            "role": "patient",
            "full_name": "Hamza Patient",
            "city": "Lahore"
        })
        assert r_pat_reg.status_code == 200
        pat_token = r_pat_reg.json()["access_token"]
        pat_headers = {"Authorization": f"Bearer {pat_token}"}

        # 3. Patient submits appointment request (zero external redirect)
        r_req = client.post("/api/v1/appointments/request", headers=pat_headers, json={
            "doctor_id": doctor_profile_id,
            "preferred_date": "2026-11-28",
            "preferred_time_range": "Morning (09:00 AM - 12:00 PM)",
            "appointment_mode": "in_person",
            "reason_for_visit": "Cardiology evaluation for intermittent chest tightness",
            "patient_phone": "0300-1234567"
        })
        assert r_req.status_code == 200
        req_data = r_req.json()
        assert req_data["status"] == "requested"
        assert req_data["preferred_date"] == "2026-11-28"
        assert req_data["preferred_time_range"] == "Morning (09:00 AM - 12:00 PM)"
        appt_id = req_data["id"]

        # 4. Patient views appointment in patient portal
        r_pat_appts = client.get("/api/v1/patient/appointments", headers=pat_headers)
        assert r_pat_appts.status_code == 200
        pat_appts = r_pat_appts.json()
        matching_pat = [a for a in pat_appts if a["id"] == appt_id]
        assert len(matching_pat) == 1
        assert matching_pat[0]["status"] == "requested"
        assert matching_pat[0]["preferred_date"] == "2026-11-28"

        # 5. Doctor views appointment in incoming practice queue
        r_doc_appts = client.get("/api/v1/doctor/appointments", headers=doc_headers)
        assert r_doc_appts.status_code == 200
        doc_appts = r_doc_appts.json()
        matching_doc = [a for a in doc_appts if a["id"] == appt_id]
        assert len(matching_doc) == 1
        assert matching_doc[0]["status"] == "requested"
        assert matching_doc[0]["preferred_date"] == "2026-11-28"

        # 6. Doctor accepts the appointment request
        r_accept = client.patch(f"/api/v1/doctor/appointments/{appt_id}/status?action=accept", headers=doc_headers)
        assert r_accept.status_code == 200
        assert r_accept.json()["status"] == "confirmed"

        # 7. Check updated status
        r_pat_appts2 = client.get("/api/v1/patient/appointments", headers=pat_headers)
        matching_pat2 = [a for a in r_pat_appts2.json() if a["id"] == appt_id]
        assert matching_pat2[0]["status"] == "confirmed"
