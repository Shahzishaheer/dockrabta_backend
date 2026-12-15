from typing import Optional, List
from pydantic import BaseModel

class SlotCreateRequest(BaseModel):
    start_time: str  # ISO format string
    end_time: str
    slot_duration_minutes: int = 30
    mode: str = "video"  # in_person, video

class SlotResponse(BaseModel):
    id: str
    doctor_id: str
    start_time: str
    end_time: str
    mode: str
    is_booked: bool

    class Config:
        from_attributes = True

class AppointmentCreateRequest(BaseModel):
    doctor_id: Optional[str] = None
    slot_id: str
    linked_assessment_id: Optional[str] = None
    appointment_mode: str = "video"
    reason_for_visit: str

class AppointmentRequestCreate(BaseModel):
    doctor_id: str  # Either DB UUID or QMED-DOC-ID
    appointment_mode: str = "in_person"  # in_person, video
    preferred_date: str
    preferred_time_range: str = "morning"  # morning, afternoon, evening
    reason_for_visit: str
    linked_assessment_id: Optional[str] = None

class AppointmentStatusUpdate(BaseModel):
    status: str  # requested, confirmed, cancelled, completed, no_show

class RescheduleRequest(BaseModel):
    new_slot_id: str

class AppointmentResponse(BaseModel):
    id: str
    patient_id: str
    doctor_id: str
    slot_id: Optional[str] = None
    linked_assessment_id: Optional[str] = None
    status: str
    appointment_mode: str
    reason_for_visit: str
    preferred_date: Optional[str] = None
    preferred_time_range: Optional[str] = None
    meeting_link: Optional[str] = None
    doctor_name: Optional[str] = None
    specialty: Optional[str] = None
    clinic_address: Optional[str] = None
    consultation_fee: Optional[float] = None
    patient_name: Optional[str] = None
    start_time: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True
