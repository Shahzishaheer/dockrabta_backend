from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import os
import uuid
from datetime import datetime
from backend.app.database import get_db
from backend.app.config import BASE_DIR
from backend.app.models.user import User, Notification
from backend.app.models.profile import PatientProfile
from backend.app.models.assessment import Assessment
from backend.app.models.appointment import Appointment
from backend.app.models.clinical import Prescription, MedicalReport, ConsultationNote
from backend.app.models.billing import PaymentTransaction
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.patient import PatientProfileUpdate, PatientProfileResponse

router = APIRouter()

@router.get("/profile", response_model=PatientProfileResponse)
def get_patient_profile(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = db.query(PatientProfile).filter(PatientProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Patient profile not found.")
    return profile

@router.patch("/profile", response_model=PatientProfileResponse)
def update_patient_profile(
    req: PatientProfileUpdate,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = db.query(PatientProfile).filter(PatientProfile.user_id == current_user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Patient profile not found.")

    for field, val in req.model_dump(exclude_unset=True).items():
        setattr(profile, field, val)

    db.commit()
    db.refresh(profile)
    return profile

@router.get("/assessments")
def get_patient_assessments(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return []
    assessments = db.query(Assessment).filter(Assessment.patient_id == profile.id).order_by(Assessment.created_at.desc()).all()
    
    result = []
    for a in assessments:
        top_cand = a.predictions[0].condition_label if a.predictions else "Under Evaluation"
        top_score = a.predictions[0].confidence_score if a.predictions else 0.0
        result.append({
            "id": a.id,
            "raw_symptoms_text": a.raw_symptoms_text,
            "is_emergency_triggered": a.is_emergency_triggered,
            "status": a.status,
            "top_condition": top_cand,
            "confidence_score": top_score,
            "created_at": a.created_at.isoformat()
        })
    return result

@router.get("/appointments")
def get_patient_appointments(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return []
    appts = db.query(Appointment).filter(Appointment.patient_id == profile.id).order_by(Appointment.created_at.desc()).all()
    
    result = []
    for appt in appts:
        result.append({
            "id": appt.id,
            "doctor_id": appt.doctor_id,
            "doctor_name": appt.doctor.full_name if appt.doctor else "Dr. Specialist",
            "specialty": appt.doctor.primary_specialty if appt.doctor else "General",
            "slot_id": appt.slot_id,
            "status": appt.status,
            "appointment_mode": appt.appointment_mode,
            "start_time": appt.slot.start_time.isoformat() if appt.slot else "",
            "preferred_date": appt.preferred_date,
            "preferred_time_range": appt.preferred_time_range,
            "reason_for_visit": appt.reason_for_visit,
            "meeting_link": appt.meeting_link,
            "created_at": appt.created_at.isoformat()
        })
    return result

@router.get("/prescriptions")
def get_patient_prescriptions(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return []
    rx_list = db.query(Prescription).filter(Prescription.patient_id == profile.id).order_by(Prescription.created_at.desc()).all()
    
    result = []
    for rx in rx_list:
        result.append({
            "id": rx.id,
            "prescription_number": rx.prescription_number,
            "appointment_id": rx.appointment_id,
            "doctor_name": rx.appointment.doctor.full_name if rx.appointment and rx.appointment.doctor else "Doctor",
            "diagnosis_summary": rx.diagnosis_summary,
            "general_instructions": rx.general_instructions,
            "status": rx.status,
            "issued_at": rx.issued_at.isoformat() if rx.issued_at else "",
            "items": [
                {
                    "medication_name": item.medication_name,
                    "dosage": item.dosage,
                    "frequency": item.frequency,
                    "duration": item.duration,
                    "special_instructions": item.special_instructions
                } for item in rx.items
            ]
        })
    return result

# =========================================================================
# Patient Medical Reports Upload & Management (Section 3.E)
# =========================================================================
REPORTS_DIR = BASE_DIR / "backend" / "uploads" / "reports"

@router.get("/reports")
def get_patient_reports(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return []

    reports = db.query(MedicalReport).filter(
        MedicalReport.patient_id == profile.id
    ).order_by(MedicalReport.created_at.desc()).all()

    return [
        {
            "id": r.id,
            "title": r.title,
            "category": r.category,
            "report_date": r.report_date,
            "file_name": r.file_name,
            "file_type": r.file_type,
            "file_size_bytes": r.file_size_bytes,
            "notes": r.notes,
            "created_at": r.created_at.isoformat()
        } for r in reports
    ]

@router.post("/reports")
async def upload_patient_report(
    title: str = Form(...),
    category: str = Form("lab"),
    report_date: str = Form(None),
    notes: str = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="Patient profile not found.")

    allowed_exts = {".pdf", ".jpg", ".jpeg", ".png"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Only PDF, JPG, and PNG documents are supported."
        )

    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File size exceeds maximum allowed limit of 15MB.")

    os.makedirs(REPORTS_DIR, exist_ok=True)
    saved_filename = f"{profile.id}_{uuid.uuid4().hex[:8]}{ext}"
    dest_path = str(REPORTS_DIR / saved_filename)
    with open(dest_path, "wb") as f:
        f.write(content)

    new_report = MedicalReport(
        patient_id=profile.id,
        title=title,
        category=category,
        report_date=report_date or datetime.utcnow().strftime("%Y-%m-%d"),
        file_name=file.filename,
        file_path=dest_path,
        file_type=ext.replace(".", "").upper(),
        file_size_bytes=len(content),
        notes=notes
    )
    db.add(new_report)
    db.commit()
    db.refresh(new_report)

    return {
        "message": "Medical report uploaded successfully.",
        "id": new_report.id,
        "title": new_report.title,
        "file_name": new_report.file_name
    }

@router.get("/reports/{report_id}/download")
def download_patient_report(
    report_id: str,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="Patient profile not found.")

    report = db.query(MedicalReport).filter(
        MedicalReport.id == report_id,
        MedicalReport.patient_id == profile.id
    ).first()

    if not report:
        raise HTTPException(status_code=404, detail="Medical report not found or access denied.")

    if not os.path.exists(report.file_path):
        raise HTTPException(status_code=404, detail="Document file not found on server.")

    return FileResponse(
        path=report.file_path,
        filename=report.file_name,
        media_type="application/octet-stream"
    )

@router.delete("/reports/{report_id}")
def delete_patient_report(
    report_id: str,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="Patient profile not found.")

    report = db.query(MedicalReport).filter(
        MedicalReport.id == report_id,
        MedicalReport.patient_id == profile.id
    ).first()

    if not report:
        raise HTTPException(status_code=404, detail="Report not found or unauthorized.")

    if os.path.exists(report.file_path):
        try:
            os.remove(report.file_path)
        except Exception:
            pass

    db.delete(report)
    db.commit()
    return {"message": "Medical report deleted successfully."}

# =========================================================================
# Patient Full Medical Records (Section 3.D)
# =========================================================================
@router.get("/records")
def get_comprehensive_medical_records(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return {}

    # Past consultations with signed clinical SOAP notes
    notes = db.query(ConsultationNote).filter(
        ConsultationNote.patient_id == profile.id,
        ConsultationNote.is_signed == True
    ).order_by(ConsultationNote.created_at.desc()).all()

    consultations_summary = [
        {
            "id": n.id,
            "appointment_id": n.appointment_id,
            "doctor_name": n.appointment.doctor.full_name if n.appointment and n.appointment.doctor else "Doctor",
            "specialty": n.appointment.doctor.primary_specialty if n.appointment and n.appointment.doctor else "General",
            "assessment": n.assessment,
            "plan": n.plan,
            "signed_at": n.signed_at.isoformat() if n.signed_at else n.created_at.isoformat()
        } for n in notes
    ]

    reports_count = db.query(MedicalReport).filter(MedicalReport.patient_id == profile.id).count()
    prescriptions_count = db.query(Prescription).filter(Prescription.patient_id == profile.id).count()

    return {
        "profile": {
            "full_name": profile.full_name,
            "city": profile.city,
            "gender": profile.gender,
            "date_of_birth": profile.date_of_birth,
            "blood_group": profile.blood_group,
            "phone_number": profile.phone_number,
            "emergency_contact": profile.emergency_contact
        },
        "clinical_history": {
            "allergies": profile.allergies or "None recorded",
            "medical_history": profile.medical_history or "None recorded",
            "total_prescriptions": prescriptions_count,
            "total_uploaded_reports": reports_count,
            "consultation_notes": consultations_summary
        }
    }

# =========================================================================
# Patient Notifications & Billing (Section 3.G & 3.H)
# =========================================================================
@router.get("/notifications")
def get_patient_notifications(
    current_user: User = Depends(require_role(["patient"])),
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

@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    notif = db.query(Notification).filter(
        Notification.id == notification_id,
        Notification.user_id == current_user.id
    ).first()
    if notif:
        notif.is_read = True
        db.commit()
    return {"status": "ok"}

@router.get("/billing")
def get_patient_billing(
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        return []

    appts = db.query(Appointment).filter(
        Appointment.patient_id == profile.id
    ).order_by(Appointment.created_at.desc()).all()

    transactions = []
    for a in appts:
        fee = a.doctor.consultation_fee if a.doctor else 2500.0
        transactions.append({
            "appointment_id": a.id,
            "doctor_name": a.doctor.full_name if a.doctor else "Doctor",
            "specialty": a.doctor.primary_specialty if a.doctor else "General",
            "date": a.slot.start_time.isoformat() if a.slot else a.created_at.isoformat(),
            "consultation_mode": a.appointment_mode,
            "fee_pkr": fee,
            "payment_status": "Paid (Verified Telehealth Token)" if a.appointment_mode == "video" else "Pay at Clinic Reception",
            "transaction_ref": f"QMED-TX-{a.id[:8].upper()}",
            "created_at": a.created_at.isoformat()
        })
    return transactions
