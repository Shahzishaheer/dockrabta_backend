from typing import Optional, List
from pydantic import BaseModel

class ConsultationNoteCreate(BaseModel):
    appointment_id: str
    subjective: str
    objective: str
    assessment: str
    plan: str
    sign_note: bool = False

class ConsultationNoteResponse(BaseModel):
    id: str
    appointment_id: str
    doctor_id: str
    patient_id: str
    subjective: str
    objective: str
    assessment: str
    plan: str
    version: int
    is_signed: bool
    signed_at: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True

class PrescriptionItemSchema(BaseModel):
    medication_name: str
    dosage: str
    frequency: str
    duration: str
    special_instructions: Optional[str] = None

class PrescriptionCreate(BaseModel):
    appointment_id: str
    diagnosis_summary: str
    general_instructions: str
    items: List[PrescriptionItemSchema]

class PrescriptionResponse(BaseModel):
    id: str
    prescription_number: str
    appointment_id: str
    doctor_id: str
    patient_id: str
    doctor_name: Optional[str] = None
    patient_name: Optional[str] = None
    diagnosis_summary: str
    general_instructions: str
    status: str
    issued_at: str
    items: List[PrescriptionItemSchema]

    class Config:
        from_attributes = True
