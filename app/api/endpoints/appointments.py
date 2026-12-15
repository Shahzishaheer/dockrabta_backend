import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import update
from backend.app.database import get_db
from backend.app.models.user import User, Notification
from backend.app.models.appointment import Appointment, AvailabilitySlot
from backend.app.models.profile import DoctorProfile
from backend.app.models.audit import AuditEvent
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.appointment import (
    AppointmentCreateRequest,
    AppointmentRequestCreate,
    AppointmentResponse,
    RescheduleRequest
)

router = APIRouter()

def resolve_doctor_profile(db: Session, doctor_identifier: str) -> DoctorProfile:
    """Resolves a doctor using database profile identifiers only."""
    doc = db.query(DoctorProfile).filter(DoctorProfile.id == doctor_identifier).first()
    if doc:
        return doc

    doc = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == doctor_identifier).first()
    if doc:
        return doc

    raise HTTPException(status_code=404, detail="Doctor profile not found in the database.")

@router.post("/", response_model=AppointmentResponse)
@router.post("/book", response_model=AppointmentResponse)
def book_appointment(
    req: AppointmentCreateRequest,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="User is not configured as a patient.")

    # Concurrency-safe slot lock (AT-016)
    stmt = (
        update(AvailabilitySlot)
        .where(AvailabilitySlot.id == req.slot_id, AvailabilitySlot.is_booked == False)
        .values(is_booked=True, version=AvailabilitySlot.version + 1)
    )
    result = db.execute(stmt)
    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The requested appointment slot is no longer available. Please select another slot."
        )

    slot = db.query(AvailabilitySlot).filter(AvailabilitySlot.id == req.slot_id).first()
    doctor_identifier = req.doctor_id or (slot.doctor_id if slot else None)
    if not doctor_identifier:
        raise HTTPException(status_code=400, detail="Doctor could not be identified for this slot.")

    doctor = resolve_doctor_profile(db, doctor_identifier)

    # Generate a unique video meeting room if video mode
    meeting_link = f"https://meet.jit.si/QMedAI-Consult-{uuid.uuid4().hex[:12]}" if req.appointment_mode == "video" else None

    # Create Appointment record
    appointment = Appointment(
        patient_id=profile.id,
        doctor_id=doctor.id,
        slot_id=req.slot_id,
        linked_assessment_id=req.linked_assessment_id,
        status="confirmed",
        appointment_mode=req.appointment_mode,
        reason_for_visit=req.reason_for_visit,
        meeting_link=meeting_link
    )
    db.add(appointment)

    # Notifications
    notif = Notification(
        user_id=current_user.id,
        title="Appointment Confirmed",
        message=f"Confirmed consultation with {doctor.full_name} for {slot.start_time.strftime('%b %d, %Y at %I:%M %p')}.",
        type="appointment",
        link="/patient/appointments"
    )
    db.add(notif)

    # Audit event
    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="patient",
        action_type="APPOINTMENT_BOOKED",
        resource_type="Appointment",
        resource_id=appointment.id,
        details_json={"doctor_id": doctor.id, "slot_id": req.slot_id}
    )
    db.add(audit)
    db.commit()
    db.refresh(appointment)

    return AppointmentResponse(
        id=appointment.id,
        patient_id=appointment.patient_id,
        doctor_id=appointment.doctor_id,
        slot_id=appointment.slot_id,
        linked_assessment_id=appointment.linked_assessment_id,
        status=appointment.status,
        appointment_mode=appointment.appointment_mode,
        reason_for_visit=appointment.reason_for_visit,
        preferred_date=appointment.preferred_date,
        preferred_time_range=appointment.preferred_time_range,
        meeting_link=appointment.meeting_link,
        doctor_name=doctor.full_name,
        specialty=doctor.primary_specialty,
        clinic_address=doctor.clinic_address,
        consultation_fee=doctor.consultation_fee,
        patient_name=profile.full_name,
        start_time=slot.start_time.isoformat() if slot else None,
        created_at=appointment.created_at.isoformat()
    )

@router.post("/request", response_model=AppointmentResponse)
def request_appointment(
    req: AppointmentRequestCreate,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    """
    Submits an internal Appointment Request for doctors without published instant digital slots.
    Completely eliminates external redirects (e.g. to Oladoc).
    """
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="User is not configured as a patient.")

    doctor = resolve_doctor_profile(db, req.doctor_id)

    appointment = Appointment(
        patient_id=profile.id,
        doctor_id=doctor.id,
        slot_id=None,
        linked_assessment_id=req.linked_assessment_id,
        status="requested",
        appointment_mode=req.appointment_mode,
        reason_for_visit=req.reason_for_visit,
        preferred_date=req.preferred_date,
        preferred_time_range=req.preferred_time_range,
        meeting_link=None
    )
    db.add(appointment)

    # Notifications
    notif_patient = Notification(
        user_id=current_user.id,
        title="Appointment Request Submitted",
        message=f"Your request to see {doctor.full_name} on {req.preferred_date} ({req.preferred_time_range}) has been sent. The clinic will confirm your consultation slot.",
        type="appointment",
        link="/patient/appointments"
    )
    db.add(notif_patient)

    if doctor.user_id:
        notif_doc = Notification(
            user_id=doctor.user_id,
            title="New Patient Booking Request",
            message=f"{profile.full_name} requested an appointment for {req.preferred_date} ({req.preferred_time_range}). Reason: {req.reason_for_visit}",
            type="appointment",
            link="/doctor/appointments"
        )
        db.add(notif_doc)

    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="patient",
        action_type="APPOINTMENT_REQUESTED",
        resource_type="Appointment",
        resource_id=appointment.id,
        details_json={"doctor_id": doctor.id, "preferred_date": req.preferred_date, "preferred_time_range": req.preferred_time_range}
    )
    db.add(audit)
    db.commit()
    db.refresh(appointment)

    return AppointmentResponse(
        id=appointment.id,
        patient_id=appointment.patient_id,
        doctor_id=appointment.doctor_id,
        slot_id=None,
        linked_assessment_id=appointment.linked_assessment_id,
        status=appointment.status,
        appointment_mode=appointment.appointment_mode,
        reason_for_visit=appointment.reason_for_visit,
        preferred_date=appointment.preferred_date,
        preferred_time_range=appointment.preferred_time_range,
        meeting_link=None,
        doctor_name=doctor.full_name,
        specialty=doctor.primary_specialty,
        clinic_address=doctor.clinic_address,
        consultation_fee=doctor.consultation_fee,
        patient_name=profile.full_name,
        start_time=f"{appointment.preferred_date} ({appointment.preferred_time_range})",
        created_at=appointment.created_at.isoformat()
    )

@router.patch("/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: str,
    req: RescheduleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Reschedules an appointment to a new slot (AT-017)."""
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    stmt = (
        update(AvailabilitySlot)
        .where(AvailabilitySlot.id == req.new_slot_id, AvailabilitySlot.is_booked == False)
        .values(is_booked=True, version=AvailabilitySlot.version + 1)
    )
    result = db.execute(stmt)
    if result.rowcount == 0:
        raise HTTPException(status_code=409, detail="The proposed new slot is not available.")

    old_slot = db.query(AvailabilitySlot).filter(AvailabilitySlot.id == appt.slot_id).first()
    if old_slot:
        old_slot.is_booked = False

    appt.slot_id = req.new_slot_id
    appt.status = "rescheduled"
    db.commit()

    return {"message": "Appointment successfully rescheduled.", "appointment_id": appt.id}

@router.patch("/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    appt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found.")

    appt.status = "cancelled"
    if appt.slot:
        appt.slot.is_booked = False

    db.commit()
    return {"message": "Appointment cancelled.", "status": "cancelled"}
