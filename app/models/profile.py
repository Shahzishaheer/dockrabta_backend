import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from backend.app.database import Base

class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    full_name = Column(String(150), nullable=False)
    gender = Column(String(20), nullable=True)
    date_of_birth = Column(String(20), nullable=True)
    blood_group = Column(String(10), nullable=True)
    city = Column(String(100), default="Lahore", nullable=False)
    phone_number = Column(String(50), nullable=True)
    emergency_contact = Column(String(100), nullable=True)
    allergies = Column(Text, nullable=True)
    medical_history = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="patient_profile")
    assessments = relationship("Assessment", back_populates="patient", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="patient", cascade="all, delete-orphan")
    prescriptions = relationship("Prescription", back_populates="patient", cascade="all, delete-orphan")
    medical_reports = relationship("MedicalReport", back_populates="patient", cascade="all, delete-orphan")

class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    full_name = Column(String(150), nullable=False)
    pmdc_number = Column(String(50), unique=True, index=True, nullable=False)
    primary_specialty = Column(String(100), index=True, nullable=False)
    sub_specialties = Column(JSON, default=list, nullable=True)
    experience_years = Column(Integer, default=1, nullable=False)
    city = Column(String(100), index=True, default="Lahore", nullable=False)
    clinic_address = Column(String(255), nullable=True)
    consultation_fee = Column(Float, default=2000.0, nullable=False)
    consultation_modes = Column(JSON, default=lambda: ["in_person", "video"], nullable=False)
    bio = Column(Text, nullable=True)
    verification_status = Column(String(50), default="under_review", nullable=False)  # draft, submitted, under_review, approved, rejected, suspended
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="doctor_profile")
    credentials = relationship("DoctorCredential", back_populates="doctor", cascade="all, delete-orphan")
    availability_slots = relationship("AvailabilitySlot", back_populates="doctor", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="doctor", cascade="all, delete-orphan")
    subscriptions = relationship("Subscription", back_populates="doctor", cascade="all, delete-orphan")

class DoctorCredential(Base):
    __tablename__ = "doctor_credentials"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    doctor_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False)
    document_type = Column(String(50), nullable=False)  # pmdc_certificate, degree, id_proof
    file_path = Column(String(500), nullable=False)
    file_hash_sha256 = Column(String(64), nullable=False)
    status = Column(String(50), default="pending", nullable=False)  # pending, accepted, rejected
    review_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    doctor = relationship("DoctorProfile", back_populates="credentials")
