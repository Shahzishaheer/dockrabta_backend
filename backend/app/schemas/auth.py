from typing import Optional
from pydantic import BaseModel, EmailStr, field_validator
from backend.app.ai_engine.model_clients import SUPPORTED_SPECIALTIES

class UserRegister(BaseModel):
    email: EmailStr
    password: str
    role: str  # 'patient' or 'doctor'
    full_name: str
    phone_number: Optional[str] = None
    city: Optional[str] = "Lahore"
    # Patient specific fields
    gender: Optional[str] = None
    date_of_birth: Optional[str] = None
    # Doctor specific fields
    pmdc_number: Optional[str] = None
    specialty: Optional[str] = None
    qualification: Optional[str] = None
    experience_years: Optional[int] = 1
    clinic_address: Optional[str] = None
    consultation_fee: Optional[float] = 2000.0
    consultation_modes: Optional[list[str]] = ["in_person", "video"]
    bio: Optional[str] = None

    @field_validator("specialty")
    @classmethod
    def validate_specialty(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in SUPPORTED_SPECIALTIES:
            raise ValueError("Select one of the supported doctor specialties.")
        return value

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: str
    full_name: str

class UserResponse(BaseModel):
    id: str
    email: str
    role: str
    is_active: bool
    is_verified: bool
    full_name: Optional[str] = None

    class Config:
        from_attributes = True

class PasswordResetRequest(BaseModel):
    email: EmailStr

class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str
