import os
import hashlib
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.config import settings
from backend.app.models.user import User, Notification
from backend.app.models.profile import DoctorProfile, DoctorCredential, PatientProfile
from backend.app.models.appointment import AvailabilitySlot, Appointment
from backend.app.models.assessment import Assessment
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.doctor import DoctorProfileUpdate, DoctorProfileResponse
from backend.app.schemas.appointment import SlotCreateRequest, SlotResponse

router = APIRouter()

@router.get("/profile", response_model=DoctorProfileResponse)
def get_doctor_profile(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")
    return profile

@router.patch("/profile", response_model=DoctorProfileResponse)
def update_doctor_profile(
    req: DoctorProfileUpdate,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    for field, val in req.model_dump(exclude_unset=True).items():
        setattr(profile, field, val)

    db.commit()
    db.refresh(profile)
    return profile

@router.post("/credentials")
async def upload_credential(
    file: UploadFile = File(...),
    document_type: str = "pmdc_certificate",
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    """Secure credential upload with SHA256 hashing and file validation (AT-023)."""
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    # Validation: allowed extensions
    allowed_exts = {".pdf", ".jpg", ".jpeg", ".png"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail="Invalid file type. Only PDF and images (JPG, PNG) are permitted.")

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:  # 10MB limit
        raise HTTPException(status_code=400, detail="File size exceeds maximum allowed limit of 10MB.")

    # Compute SHA256
    file_hash = hashlib.sha256(content).hexdigest()
    
    # Save file
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    filename = f"{profile.id}_{uuid.uuid4().hex[:8]}{ext}"
    dest_path = os.path.join(settings.UPLOAD_DIR, filename)
    with open(dest_path, "wb") as f:
        f.write(content)

    cred = DoctorCredential(
        doctor_id=profile.id,
        document_type=document_type,
        file_path=dest_path,
        file_hash_sha256=file_hash,
        status="pending"
    )
    db.add(cred)
    profile.verification_status = "submitted"
    db.commit()

    return {"message": "Credential document uploaded successfully.", "file_hash": file_hash, "status": "pending"}

@router.post("/schedule/slots")
def create_availability_slots(
    req: SlotCreateRequest,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    start_dt = datetime.fromisoformat(req.start_time)
    end_dt = datetime.fromisoformat(req.end_time)

    slot = AvailabilitySlot(
        doctor_id=profile.id,
        start_time=start_dt,
        end_time=end_dt,
        slot_duration_minutes=req.slot_duration_minutes,
        mode=req.mode,
        is_booked=False
    )
    db.add(slot)
    db.commit()
    db.refresh(slot)

    return {
        "id": slot.id,
        "doctor_id": slot.doctor_id,
        "start_time": slot.start_time.isoformat(),
        "end_time": slot.end_time.isoformat(),
        "mode": slot.mode,
        "is_booked": slot.is_booked
    }

@router.get("/appointments")
def get_doctor_appointments(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        return []

    appts = db.query(Appointment).filter(
        Appointment.doctor_id == profile.id
    ).order_by(Appointment.created_at.desc()).all()

    return [
        {
            "id": a.id,
            "patient_id": a.patient_id,
            "patient_name": a.patient.full_name if a.patient else "Patient",
            "slot_id": a.slot_id,
            "status": a.status,
            "appointment_mode": a.appointment_mode,
            "start_time": a.slot.start_time.isoformat() if a.slot else None,
            "preferred_date": a.preferred_date,
            "preferred_time_range": a.preferred_time_range,
            "reason_for_visit": a.reason_for_visit,
            "meeting_link": a.meeting_link,
            "linked_assessment_id": a.linked_assessment_id,
            "created_at": a.created_at.isoformat()
        } for a in appts
    ]

@router.get("/patients/{patient_id}/dossier")
def get_patient_dossier(
    patient_id: str,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    """
    Access authorized clinical dossier.
    Requires an active or historical appointment relationship between doctor and patient (AT-007).
    """
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    # Verify authorized relationship
    has_relationship = db.query(Appointment).filter(
        Appointment.doctor_id == profile.id,
        Appointment.patient_id == patient_id
    ).first()

    if not has_relationship:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access Denied: You do not have an active or authorized clinical care relationship with this patient."
        )

    patient = db.query(PatientProfile).filter(PatientProfile.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient profile not found.")

    # Retrieve patient's assessments and linked explanations
    assessments_data = []
    for a in patient.assessments:
        top_cand = a.predictions[0].condition_label if a.predictions else "None"
        exp_summary = a.predictions[0].explanation.summary_doctor if (a.predictions and a.predictions[0].explanation) else None
        assessments_data.append({
            "id": a.id,
            "raw_symptoms_text": a.raw_symptoms_text,
            "created_at": a.created_at.isoformat(),
            "top_condition": top_cand,
            "doctor_explanation": exp_summary
        })

    return {
        "patient_id": patient.id,
        "full_name": patient.full_name,
        "gender": patient.gender,
        "date_of_birth": patient.date_of_birth,
        "blood_group": patient.blood_group,
        "city": patient.city,
        "allergies": patient.allergies,
        "medical_history": patient.medical_history,
        "assessments": assessments_data
    }

@router.get("/slots")
def get_my_availability_slots(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    slots = db.query(AvailabilitySlot).filter(
        AvailabilitySlot.doctor_id == profile.id
    ).order_by(AvailabilitySlot.start_time.asc()).all()

    return [
        {
            "id": s.id,
            "doctor_id": s.doctor_id,
            "start_time": s.start_time.isoformat(),
            "end_time": s.end_time.isoformat(),
            "slot_duration_minutes": s.slot_duration_minutes,
            "mode": s.mode,
            "is_booked": s.is_booked
        } for s in slots
    ]

@router.delete("/slots/{slot_id}")
def delete_availability_slot(
    slot_id: str,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    slot = db.query(AvailabilitySlot).filter(
        AvailabilitySlot.id == slot_id,
        AvailabilitySlot.doctor_id == profile.id
    ).first()

    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found.")
    if slot.is_booked:
        raise HTTPException(status_code=400, detail="Cannot delete an already booked appointment slot.")

    db.delete(slot)
    db.commit()
    return {"message": "Availability slot successfully removed."}

@router.get("/patients")
def get_my_patients(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        return []

    # Query distinct patients through appointments
    appts = db.query(Appointment).filter(Appointment.doctor_id == profile.id).all()
    seen_patient_ids = set()
    patients_list = []

    for a in appts:
        if a.patient and a.patient.id not in seen_patient_ids:
            seen_patient_ids.add(a.patient.id)
            patients_list.append({
                "id": a.patient.id,
                "full_name": a.patient.full_name,
                "gender": a.patient.gender,
                "city": a.patient.city,
                "blood_group": a.patient.blood_group,
                "allergies": a.patient.allergies,
                "last_visit": a.created_at.isoformat(),
                "total_consultations": len([x for x in appts if x.patient_id == a.patient.id])
            })

    return patients_list

@router.get("/prescriptions")
def get_my_issued_prescriptions(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    from backend.app.models.clinical import Prescription
    profile = current_user.doctor_profile
    if not profile:
        return []

    rx_list = db.query(Prescription).filter(
        Prescription.doctor_id == profile.id
    ).order_by(Prescription.created_at.desc()).all()

    return [
        {
            "id": rx.id,
            "prescription_number": rx.prescription_number,
            "patient_name": rx.patient.full_name if rx.patient else "Patient",
            "patient_id": rx.patient_id,
            "diagnosis_summary": rx.diagnosis_summary,
            "general_instructions": rx.general_instructions,
            "status": rx.status,
            "issued_at": rx.issued_at.isoformat(),
            "items_count": len(rx.items)
        } for rx in rx_list
    ]

# =========================================================================
# Doctor Appointment Actions & Clinical Status (Section 4.C)
# =========================================================================
@router.patch("/appointments/{appointment_id}/status")
def update_appointment_status_doctor(
    appointment_id: str,
    action: str,  # 'accept', 'reject', 'completed'
    notes: str = "",
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=403, detail="Doctor profile required.")

    appt = db.query(Appointment).filter(
        Appointment.id == appointment_id,
        Appointment.doctor_id == profile.id
    ).first()

    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found or not assigned to you.")

    if action == "accept":
        appt.status = "confirmed"
    elif action == "reject":
        appt.status = "cancelled"
        if appt.slot:
            appt.slot.is_booked = False
    elif action == "completed":
        appt.status = "completed"
    else:
        raise HTTPException(status_code=400, detail="Action must be 'accept', 'reject', or 'completed'.")

    # Add notification for patient
    if appt.patient and appt.patient.user_id:
        notif_msg = f"Your appointment with {profile.full_name} has been {appt.status}."
        if notes:
            notif_msg += f" Note: {notes}"
        new_notif = Notification(
            user_id=appt.patient.user_id,
            title=f"Appointment {appt.status.capitalize()}",
            message=notif_msg,
            type="appointment",
            link="/patient/appointments"
        )
        db.add(new_notif)

    db.commit()
    return {"message": f"Appointment successfully updated to {appt.status}.", "status": appt.status}

# =========================================================================
# Doctor Practice Earnings (Section 4.I)
# =========================================================================
@router.get("/earnings")
def get_doctor_earnings(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        return {"total_earnings": 0, "completed_appointments": 0, "transactions": []}

    completed_appts = db.query(Appointment).filter(
        Appointment.doctor_id == profile.id,
        Appointment.status == "completed"
    ).order_by(Appointment.created_at.desc()).all()

    fee_per_appt = profile.consultation_fee or 2500.0
    total_earnings = len(completed_appts) * fee_per_appt

    transactions = [
        {
            "appointment_id": a.id,
            "patient_name": a.patient.full_name if a.patient else "Patient",
            "date": a.created_at.isoformat(),
            "consultation_mode": a.appointment_mode,
            "fee_pkr": fee_per_appt,
            "status": "cleared"
        } for a in completed_appts
    ]

    return {
        "total_earnings": total_earnings,
        "completed_appointments": len(completed_appts),
        "consultation_fee": fee_per_appt,
        "transactions": transactions
    }

# =========================================================================
# Doctor Notifications (Section 4.J)
# =========================================================================
@router.get("/notifications")
def get_doctor_notifications(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    notifs = db.query(Notification).filter(
        Notification.user_id == current_user.id
    ).order_by(Notification.created_at.desc()).limit(30).all()

    return [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "type": n.type,
            "is_read": n.is_read,
            "link": n.link,
            "created_at": n.created_at.isoformat()
        } for n in notifs
    ]
