from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.profile import DoctorProfile, DoctorCredential, PatientProfile
from backend.app.models.directory import DoctorContactListing
from backend.app.models.appointment import Appointment, SpecialtyMapping
from backend.app.models.audit import AuditEvent
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.services.recommendation_service import recommendation_service

router = APIRouter()

@router.get("/verifications")
def get_pending_verifications(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    docs = db.query(DoctorProfile).filter(
        DoctorProfile.verification_status.in_(["submitted", "under_review"])
    ).all()

    results = []
    for d in docs:
        creds = [
            {
                "id": c.id,
                "document_type": c.document_type,
                "file_path": c.file_path,
                "file_hash_sha256": c.file_hash_sha256,
                "status": c.status
            } for c in d.credentials
        ]
        results.append({
            "id": d.id,
            "full_name": d.full_name,
            "pmdc_number": d.pmdc_number,
            "primary_specialty": d.primary_specialty,
            "city": d.city,
            "verification_status": d.verification_status,
            "credentials": creds,
            "created_at": d.created_at.isoformat()
        })
    return results

@router.post("/verifications/{doctor_id}/decide")
def decide_verification(
    doctor_id: str,
    action: str,  # 'approve' or 'reject'
    notes: str = "",
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    doc = db.query(DoctorProfile).filter(DoctorProfile.id == doctor_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Doctor not found.")

    if action == "approve":
        doc.verification_status = "approved"
        doc.verified_at = datetime.utcnow()
        if doc.user:
            doc.user.is_verified = True
    elif action == "reject":
        doc.verification_status = "rejected"
    else:
        raise HTTPException(status_code=400, detail="Action must be 'approve' or 'reject'.")

    # Update credential records
    for c in doc.credentials:
        c.status = "accepted" if action == "approve" else "rejected"
        c.review_notes = notes

    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="admin",
        action_type=f"DOCTOR_VERIFICATION_{action.upper()}",
        resource_type="DoctorProfile",
        resource_id=doc.id,
        details_json={"notes": notes, "pmdc": doc.pmdc_number}
    )
    db.add(audit)
    db.commit()

    return {"message": f"Doctor verification {action}d successfully.", "status": doc.verification_status}

@router.get("/users")
def get_all_users(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    users = db.query(User).order_by(User.created_at.desc()).all()
    results = []
    for u in users:
        name = u.email
        if u.patient_profile:
            name = u.patient_profile.full_name
        elif u.doctor_profile:
            name = u.doctor_profile.full_name
        results.append({
            "id": u.id,
            "email": u.email,
            "role": u.role,
            "full_name": name,
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "created_at": u.created_at.isoformat()
        })
    return results

@router.patch("/users/{user_id}/status")
def toggle_user_status(
    user_id: str,
    is_active: bool,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = is_active
    db.commit()
    return {"message": f"User status updated to {'active' if is_active else 'suspended'}."}

@router.get("/audit-logs")
def get_audit_logs(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    events = db.query(AuditEvent).order_by(AuditEvent.timestamp.desc()).limit(100).all()
    return [
        {
            "id": e.id,
            "actor_user_id": e.actor_user_id,
            "actor_role": e.actor_role,
            "action_type": e.action_type,
            "resource_type": e.resource_type,
            "resource_id": e.resource_id,
            "status": e.status,
            "details": e.details_json,
            "timestamp": e.timestamp.isoformat()
        } for e in events
    ]

@router.get("/ai-models")
def get_ai_models_status(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    metadata = recommendation_service.get_metadata()
    total_doctors = db.query(DoctorContactListing).count()
    total_specialties = db.query(DoctorContactListing.specialist).distinct().count()
    return {
        "recommendation_engine": {
            "name": "Database Doctor Listings",
            "total_doctors": total_doctors,
            "total_specialties": total_specialties,
            "is_loaded": recommendation_service.is_loaded,
            "source_file": "qmed_doctors_recommendations.json"
        },
        "search_engine": {
            "name": "Bilingual Clinical NLP Query Parser (English & Roman Urdu)",
            "supported_specialties": metadata["total_specialties"],
            "is_loaded": True
        },
        "safety_gate": {
            "name": "Deterministic Medical Emergency 1122 Screener",
            "status": "active"
        }
    }

# =========================================================================
# Platform Statistics & Analytics (Section 5 Overview & F)
# =========================================================================
@router.get("/stats")
def get_platform_statistics(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    total_patients = db.query(User).filter(User.role == "patient").count()
    total_doctors = db.query(User).filter(User.role == "doctor").count()
    verified_doctors = db.query(DoctorProfile).filter(DoctorProfile.verification_status == "approved").count()
    pending_approvals = db.query(DoctorProfile).filter(DoctorProfile.verification_status.in_(["submitted", "under_review"])).count()
    rejected_doctors = db.query(DoctorProfile).filter(DoctorProfile.verification_status == "rejected").count()

    total_appts = db.query(Appointment).count()
    confirmed_appts = db.query(Appointment).filter(Appointment.status == "confirmed").count()
    completed_appts = db.query(Appointment).filter(Appointment.status == "completed").count()
    cancelled_appts = db.query(Appointment).filter(Appointment.status == "cancelled").count()
    pending_appts = db.query(Appointment).filter(Appointment.status == "pending").count()

    # Calculate actual revenue from completed visits
    completed_rows = db.query(Appointment).filter(Appointment.status == "completed").all()
    total_revenue = sum([a.doctor.consultation_fee for a in completed_rows if a.doctor and a.doctor.consultation_fee])

    return {
        "patients": total_patients,
        "doctors": total_doctors,
        "verified_doctors": verified_doctors,
        "pending_approvals": pending_approvals,
        "rejected_doctors": rejected_doctors,
        "users": {
            "total_patients": total_patients,
            "total_doctors": total_doctors,
            "verified_doctors": verified_doctors,
            "pending_approvals": pending_approvals,
            "rejected_doctors": rejected_doctors
        },
        "appointments": {
            "total": total_appts,
            "confirmed": confirmed_appts,
            "completed": completed_appts,
            "cancelled": cancelled_appts,
            "pending": pending_appts
        },
        "financials": {
            "total_verified_revenue": total_revenue,
            "verified_revenue_pkr": total_revenue,
            "currency": "PKR"
        },
        "directory": {
            "total_database_contact_listings": db.query(DoctorContactListing).count()
        }
    }

# =========================================================================
# Appointment Management (Section 5.C)
# =========================================================================
@router.get("/appointments")
def get_all_appointments_admin(
    status_filter: str = None,
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    query = db.query(Appointment)
    if status_filter and status_filter != "all":
        query = query.filter(Appointment.status == status_filter)

    appts = query.order_by(Appointment.created_at.desc()).limit(200).all()

    return [
        {
            "id": a.id,
            "patient_id": a.patient_id,
            "patient_name": a.patient.full_name if a.patient else "Patient",
            "doctor_id": a.doctor_id,
            "doctor_name": a.doctor.full_name if a.doctor else "Doctor",
            "specialty": a.doctor.primary_specialty if a.doctor else "General",
            "date": a.slot.start_time.isoformat() if a.slot else a.created_at.isoformat(),
            "consultation_mode": a.appointment_mode,
            "status": a.status,
            "reason_for_visit": a.reason_for_visit,
            "meeting_link": a.meeting_link,
            "fee_pkr": a.doctor.consultation_fee if a.doctor else 2500.0,
            "created_at": a.created_at.isoformat()
        } for a in appts
    ]

@router.patch("/appointments/{appointment_id}/status")
def update_appointment_status_admin(
    appointment_id: str,
    new_status: str,  # 'confirmed', 'completed', 'cancelled'
    reason: str = "",
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    old_status = appt.status
    appt.status = new_status
    if new_status == "cancelled" and appt.slot:
        appt.slot.is_booked = False

    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="admin",
        action_type="ADMIN_APPOINTMENT_MODIFIED",
        resource_type="Appointment",
        resource_id=appt.id,
        details_json={"from": old_status, "to": new_status, "reason": reason}
    )
    db.add(audit)
    db.commit()

    return {"message": f"Appointment status updated to {new_status}.", "status": appt.status}

# =========================================================================
# Specialty Directory Management (Section 5.D)
# =========================================================================
@router.get("/specialties")
def get_admin_specialties(
    current_user: User = Depends(require_role(["admin"])),
    db: Session = Depends(get_db)
):
    return recommendation_service.get_specialty_directory()
