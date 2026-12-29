import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from backend.app.database import Base

class SpecialtyMapping(Base):
    __tablename__ = "specialty_mappings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    condition_label = Column(String(150), unique=True, nullable=False, index=True)
    recommended_specialty = Column(String(100), nullable=False)
    secondary_specialty = Column(String(100), nullable=True)
    urgency_tier = Column(String(50), default="routine", nullable=False)  # routine, priority, emergency

class AvailabilitySlot(Base):
    __tablename__ = "availability_slots"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    doctor_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    start_time = Column(DateTime, nullable=False, index=True)
    end_time = Column(DateTime, nullable=False)
    slot_duration_minutes = Column(Integer, default=30, nullable=False)
    mode = Column(String(20), default="video", nullable=False)  # in_person, video
    is_booked = Column(Boolean, default=False, nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)  # concurrency control tag

    doctor = relationship("DoctorProfile", back_populates="availability_slots")
    appointment = relationship("Appointment", back_populates="slot", uselist=False)

class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_id = Column(String(36), ForeignKey("patient_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    slot_id = Column(String(36), ForeignKey("availability_slots.id", ondelete="SET NULL"), unique=False, nullable=True)
    linked_assessment_id = Column(String(36), ForeignKey("assessments.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(50), default="confirmed", nullable=False)  # requested, pending, confirmed, proposed_reschedule, rescheduled, cancelled, completed, no_show
    appointment_mode = Column(String(20), default="video", nullable=False)
    reason_for_visit = Column(Text, nullable=False)
    preferred_date = Column(String(50), nullable=True)
    preferred_time_range = Column(String(50), nullable=True)
    proposed_reschedule_slot_id = Column(String(36), nullable=True)
    meeting_link = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    patient = relationship("PatientProfile", back_populates="appointments")
    doctor = relationship("DoctorProfile", back_populates="appointments")
    slot = relationship("AvailabilitySlot", back_populates="appointment")
    linked_assessment = relationship("Assessment", back_populates="linked_appointments")
    consultation_note = relationship("ConsultationNote", back_populates="appointment", uselist=False, cascade="all, delete-orphan")
    prescription = relationship("Prescription", back_populates="appointment", uselist=False, cascade="all, delete-orphan")
