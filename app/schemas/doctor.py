from typing import Optional, List
from pydantic import BaseModel, field_validator
from backend.app.ai_engine.model_clients import SUPPORTED_SPECIALTIES

class DoctorProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    primary_specialty: Optional[str] = None
    sub_specialties: Optional[List[str]] = None
    experience_years: Optional[int] = None
    city: Optional[str] = None
    clinic_address: Optional[str] = None
    consultation_fee: Optional[float] = None
    consultation_modes: Optional[List[str]] = None
    bio: Optional[str] = None

    @field_validator("primary_specialty")
    @classmethod
    def validate_specialty(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in SUPPORTED_SPECIALTIES:
            raise ValueError("Select one of the supported doctor specialties.")
        return value

class DoctorCredentialResponse(BaseModel):
    id: str
    document_type: str
    file_path: str
    status: str
    review_notes: Optional[str] = None

    class Config:
        from_attributes = True

class DoctorProfileResponse(BaseModel):
    id: str
    user_id: str
    full_name: str
    pmdc_number: str
    primary_specialty: str
    sub_specialties: Optional[List[str]] = []
    experience_years: int
    city: str
    clinic_address: Optional[str] = None
    consultation_fee: float
    consultation_modes: List[str]
    bio: Optional[str] = None
    verification_status: str
    verified_at: Optional[str] = None
    credentials: Optional[List[DoctorCredentialResponse]] = []

    class Config:
        from_attributes = True
