import uuid
import hashlib
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.appointment import Appointment
from backend.app.models.clinical import ConsultationNote, Prescription, PrescriptionItem
from backend.app.models.audit import AuditEvent
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.clinical import (
    ConsultationNoteCreate,
    ConsultationNoteResponse,
    PrescriptionCreate,
    PrescriptionResponse
)

router = APIRouter()

@router.post("/consultation-notes", response_model=ConsultationNoteResponse)
def save_consultation_note(
    req: ConsultationNoteCreate,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=403, detail="Only doctors may create clinical notes.")

    appt = db.query(Appointment).filter(
        Appointment.id == req.appointment_id,
        Appointment.doctor_id == profile.id
    ).first()

    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found or not assigned to you.")

    # Check existing note
    note = db.query(ConsultationNote).filter(ConsultationNote.appointment_id == req.appointment_id).first()
    if note:
        if note.is_signed:
            raise HTTPException(status_code=400, detail="Cannot edit a signed clinical consultation note.")
        note.subjective = req.subjective
        note.objective = req.objective
        note.assessment = req.assessment
        note.plan = req.plan
        note.version += 1
        if req.sign_note:
            note.is_signed = True
            note.signed_at = datetime.utcnow()
    else:
        note = ConsultationNote(
            appointment_id=appt.id,
            doctor_id=profile.id,
            patient_id=appt.patient_id,
            subjective=req.subjective,
            objective=req.objective,
            assessment=req.assessment,
            plan=req.plan,
            is_signed=req.sign_note,
            signed_at=datetime.utcnow() if req.sign_note else None
        )
        db.add(note)

    db.commit()
    db.refresh(note)

    return ConsultationNoteResponse(
        id=note.id,
        appointment_id=note.appointment_id,
        doctor_id=note.doctor_id,
        patient_id=note.patient_id,
        subjective=note.subjective,
        objective=note.objective,
        assessment=note.assessment,
        plan=note.plan,
        version=note.version,
        is_signed=note.is_signed,
        signed_at=note.signed_at.isoformat() if note.signed_at else None,
        created_at=note.created_at.isoformat()
    )

@router.get("/consultation-notes/{appointment_id}", response_model=ConsultationNoteResponse)
def get_consultation_note(
    appointment_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    note = db.query(ConsultationNote).filter(ConsultationNote.appointment_id == appointment_id).first()
    if not note:
        raise HTTPException(status_code=404, detail="Consultation note not found.")

    # Authorization
    if current_user.role == "patient" and note.patient_id != current_user.patient_profile.id:
        raise HTTPException(status_code=403, detail="Unauthorized")
    if current_user.role == "doctor" and note.doctor_id != current_user.doctor_profile.id:
        raise HTTPException(status_code=403, detail="Unauthorized")

    return ConsultationNoteResponse(
        id=note.id,
        appointment_id=note.appointment_id,
        doctor_id=note.doctor_id,
        patient_id=note.patient_id,
        subjective=note.subjective,
        objective=note.objective,
        assessment=note.assessment,
        plan=note.plan,
        version=note.version,
        is_signed=note.is_signed,
        signed_at=note.signed_at.isoformat() if note.signed_at else None,
        created_at=note.created_at.isoformat()
    )

@router.post("/prescriptions", response_model=PrescriptionResponse)
def issue_prescription(
    req: PrescriptionCreate,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    """Issues immutable digital electronic prescription (AT-018, AT-019)."""
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=403, detail="Only doctors may issue prescriptions.")

    appt = db.query(Appointment).filter(
        Appointment.id == req.appointment_id,
        Appointment.doctor_id == profile.id
    ).first()

    if not appt:
        raise HTTPException(status_code=404, detail="Appointment not found or not assigned to you.")

    rx_num = f"RX-{uuid.uuid4().hex[:8].upper()}"
    sig_payload = f"{rx_num}:{profile.id}:{appt.patient_id}:{datetime.utcnow().isoformat()}"
    sig_hash = hashlib.sha256(sig_payload.encode()).hexdigest()

    prescription = Prescription(
        prescription_number=rx_num,
        appointment_id=appt.id,
        doctor_id=profile.id,
        patient_id=appt.patient_id,
        diagnosis_summary=req.diagnosis_summary,
        general_instructions=req.general_instructions,
        status="issued",
        digital_signature_hash=sig_hash
    )
    db.add(prescription)
    db.flush()

    for item in req.items:
        rx_item = PrescriptionItem(
            prescription_id=prescription.id,
            medication_name=item.medication_name,
            dosage=item.dosage,
            frequency=item.frequency,
            duration=item.duration,
            special_instructions=item.special_instructions
        )
        db.add(rx_item)

    # Mark appointment as completed
    appt.status = "completed"

    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="doctor",
        action_type="PRESCRIPTION_ISSUED",
        resource_type="Prescription",
        resource_id=prescription.id,
        details_json={"prescription_number": rx_num}
    )
    db.add(audit)
    db.commit()
    db.refresh(prescription)

    return PrescriptionResponse(
        id=prescription.id,
        prescription_number=prescription.prescription_number,
        appointment_id=prescription.appointment_id,
        doctor_id=prescription.doctor_id,
        patient_id=prescription.patient_id,
        doctor_name=profile.full_name,
        patient_name=appt.patient.full_name if appt.patient else "Patient",
        diagnosis_summary=prescription.diagnosis_summary,
        general_instructions=prescription.general_instructions,
        status=prescription.status,
        issued_at=prescription.issued_at.isoformat(),
        items=req.items
    )
