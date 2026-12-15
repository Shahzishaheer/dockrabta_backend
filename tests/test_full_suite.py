import pytest
import uuid
from fastapi.testclient import TestClient
from backend.app.main import app

def test_complete_platform_lifecycle():
    with TestClient(app) as client:
        # 1. Health checks
        r_live = client.get("/api/v1/health/live")
        assert r_live.status_code == 200
        r_ready = client.get("/api/v1/health/ready")
        assert r_ready.status_code == 200
        assert r_ready.json()["database"] == "connected"

        # 2. Patient Registration
        p_email = f"patient.e2e.{id(object())}@test.com"
        r_reg = client.post("/api/v1/auth/register", json={
            "email": p_email,
            "password": "Password@123",
            "role": "patient",
            "full_name": "Hamza Patient",
            "city": "Lahore"
        })
        assert r_reg.status_code == 200
        p_token = r_reg.json()["access_token"]
        p_headers = {"Authorization": f"Bearer {p_token}"}

        # 3. Doctor Registration
        uid = uuid.uuid4().hex[:6]
        d_email = f"doctor.e2e.{uid}@test.com"
        r_dreg = client.post("/api/v1/auth/register", json={
            "email": d_email,
            "password": "Password@123",
            "role": "doctor",
            "full_name": "Dr. Usman Ali",
            "pmdc_number": f"PMDC-{uid}-P",
            "specialty": "General Physician",
            "city": "Lahore"
        })
        assert r_dreg.status_code == 200
        d_token = r_dreg.json()["access_token"]
        d_headers = {"Authorization": f"Bearer {d_token}"}

        # 4. Doctor Publishes Availability Slot
        r_slot = client.post("/api/v1/doctor/schedule/slots", headers=d_headers, json={
            "start_time": "2026-11-25T14:00:00",
            "end_time": "2026-11-25T14:30:00",
            "slot_duration_minutes": 30,
            "mode": "video"
        })
        assert r_slot.status_code == 200
        slot_id = r_slot.json()["id"]
        doctor_id = r_slot.json()["doctor_id"]

        # 5. Patient Submits Assessment with Roman Urdu Negation (AT-008, AT-011)
        r_ass = client.post("/api/v1/assessments/", headers=p_headers, json={
            "raw_symptoms_text": "mujhe bukhar aur sar dard hai lekin khansi nahi hai",
            "duration_days": 2,
            "severity": "moderate"
        })
        assert r_ass.status_code == 200
        ass_res = r_ass.json()
        assert ass_res["is_emergency_triggered"] is False
        assert len(ass_res["candidates"]) > 0
        assessment_id = ass_res["id"]

        # 6. Patient Books Slot with Doctor
        r_book = client.post("/api/v1/appointments/", headers=p_headers, json={
            "doctor_id": doctor_id,
            "slot_id": slot_id,
            "linked_assessment_id": assessment_id,
            "appointment_mode": "video",
            "reason_for_visit": "Fever consultation"
        })
        assert r_book.status_code == 200
        appt_id = r_book.json()["id"]
        patient_id = r_book.json()["patient_id"]

        # 7. Doctor Views Authorized Patient Dossier (AT-007)
        r_dossier = client.get(f"/api/v1/doctor/patients/{patient_id}/dossier", headers=d_headers)
        assert r_dossier.status_code == 200
        assert r_dossier.json()["full_name"] == "Hamza Patient"
        assert len(r_dossier.json()["assessments"]) > 0

        # 8. Doctor Writes and Signs SOAP Consultation Note (AT-027)
        r_note = client.post("/api/v1/clinical/consultation-notes", headers=d_headers, json={
            "appointment_id": appt_id,
            "subjective": "Patient reports fever for 2 days. No cough.",
            "objective": "T 101F, Pulse 84.",
            "assessment": "Viral Syndrome vs Early Typhoid.",
            "plan": "Hydration, antipyretics, review in 48h.",
            "sign_note": True
        })
        assert r_note.status_code == 200
        assert r_note.json()["is_signed"] is True

        # Attempting to edit a signed note must be rejected
        r_edit_signed = client.post("/api/v1/clinical/consultation-notes", headers=d_headers, json={
            "appointment_id": appt_id,
            "subjective": "Altering note",
            "objective": "Altered",
            "assessment": "Altered",
            "plan": "Altered"
        })
        assert r_edit_signed.status_code == 400

        # 9. Doctor Issues Prescription (AT-018)
        r_rx = client.post("/api/v1/clinical/prescriptions", headers=d_headers, json={
            "appointment_id": appt_id,
            "diagnosis_summary": "Viral Fever",
            "general_instructions": "Take medicines after food with plenty of water.",
            "items": [
                {
                    "medication_name": "Paracetamol",
                    "dosage": "500mg",
                    "frequency": "TDS",
                    "duration": "5 days",
                    "special_instructions": "Take after meals"
                }
            ]
        })
        assert r_rx.status_code == 200
        assert "RX-" in r_rx.json()["prescription_number"]

        # Patient cannot call doctor prescription issuance (AT-019)
        r_rx_unauth = client.post("/api/v1/clinical/prescriptions", headers=p_headers, json={
            "appointment_id": appt_id,
            "diagnosis_summary": "Fake",
            "general_instructions": "Fake",
            "items": []
        })
        assert r_rx_unauth.status_code == 403

        # 10. Patient Views Their Prescriptions
        r_patient_rx = client.get("/api/v1/patient/prescriptions", headers=p_headers)
        assert r_patient_rx.status_code == 200
        assert len(r_patient_rx.json()) > 0
        assert r_patient_rx.json()[0]["diagnosis_summary"] == "Viral Fever"

        # 11. Doctor Manual Bank Transfer Upload (AT-020)
        r_plans = client.get("/api/v1/billing/plans")
        plan_id = r_plans.json()[1]["id"]  # Professional plan
        r_pay = client.post("/api/v1/billing/manual-transfer", headers=d_headers, json={
            "plan_id": plan_id,
            "amount_pkr": 4999.0,
            "bank_name": "Meezan Bank",
            "transaction_reference": f"TRX-{id(object())}"
        })
        assert r_pay.status_code == 200
        assert r_pay.json()["status"] == "pending_manual_verification"

        # 12. Payment Webhook Replay Protection (AT-021)
        webhook_idempotency = f"idem-key-{id(object())}"
        r_wb1 = client.post(
            "/api/v1/billing/webhooks/jazzcash",
            headers={"x-idempotency-key": webhook_idempotency},
            json={"amount": 4999.0, "doctor_id": doctor_id}
        )
        assert r_wb1.status_code == 200
        assert r_wb1.json()["status"] == "processed"

        # Replay duplicate webhook
        r_wb2 = client.post(
            "/api/v1/billing/webhooks/jazzcash",
            headers={"x-idempotency-key": webhook_idempotency},
            json={"amount": 4999.0, "doctor_id": doctor_id}
        )
        assert r_wb2.status_code == 200
        assert r_wb2.json()["status"] == "ignored_duplicate"
