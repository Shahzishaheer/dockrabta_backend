from typing import Optional
from pydantic import BaseModel

class PatientProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    gender: Optional[str] = None
    date_of_birth: Optional[str] = None
    blood_group: Optional[str] = None
    city: Optional[str] = None
    phone_number: Optional[str] = None
    emergency_contact: Optional[str] = None
    allergies: Optional[str] = None
    medical_history: Optional[str] = None

class PatientProfileResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    gender: Optional[str] = None
    date_of_birth: Optional[str] = None
    blood_group: Optional[str] = None
    city: str
    phone_number: Optional[str] = None
    emergency_contact: Optional[str] = None
    allergies: Optional[str] = None
    medical_history: Optional[str] = None

    class Config:
        from_attributes = True
