import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from backend.app.database import Base

class Assessment(Base):
    __tablename__ = "assessments"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_id = Column(String(36), ForeignKey("patient_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    raw_symptoms_text = Column(Text, nullable=False)
    language_detected = Column(String(20), default="en", nullable=False)
    is_emergency_triggered = Column(Boolean, default=False, nullable=False)
    emergency_reasons = Column(JSON, default=list, nullable=True)
    status = Column(String(50), default="completed", nullable=False)  # pending, processing, completed, needs_clarification, failed
    pipeline_version = Column(String(50), default="1.0.0", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    patient = relationship("PatientProfile", back_populates="assessments")
    symptom_facts = relationship("SymptomFact", back_populates="assessment", cascade="all, delete-orphan")
    predictions = relationship("Prediction", back_populates="assessment", cascade="all, delete-orphan")
    linked_appointments = relationship("Appointment", back_populates="linked_assessment")

class SymptomFact(Base):
    __tablename__ = "symptom_facts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    assessment_id = Column(String(36), ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False)
    symptom_name = Column(String(100), nullable=False)
    is_negated = Column(Boolean, default=False, nullable=False)
    severity = Column(String(20), default="moderate", nullable=False)
    duration_days = Column(Float, default=1.0, nullable=False)
    body_location = Column(String(100), nullable=True)
    uncertainty_flag = Column(Boolean, default=False, nullable=False)
    provenance = Column(String(50), default="free_text", nullable=False)

    assessment = relationship("Assessment", back_populates="symptom_facts")

class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    assessment_id = Column(String(36), ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False)
    model_type = Column(String(50), default="specialty_referral", nullable=False)  # specialty_referral, clinical_triage
    condition_label = Column(String(150), nullable=False)
    rank_order = Column(Integer, default=1, nullable=False)
    confidence_score = Column(Float, nullable=False)
    is_qsvc_supported = Column(Boolean, default=False, nullable=False)
    arbiter_agreement_status = Column(String(50), default="verified", nullable=False)

    assessment = relationship("Assessment", back_populates="predictions")
    explanation = relationship("Explanation", back_populates="prediction", uselist=False, cascade="all, delete-orphan")

class Explanation(Base):
    __tablename__ = "explanations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    prediction_id = Column(String(36), ForeignKey("predictions.id", ondelete="CASCADE"), unique=True, nullable=False)
    explainer_type = Column(String(50), default="Clinical_NLP_Attribution", nullable=False)
    feature_contributions = Column(JSON, default=list, nullable=False)  # list of {feature, weight, direction}
    summary_patient = Column(Text, nullable=False)
    summary_doctor = Column(Text, nullable=False)
    computation_latency_ms = Column(Integer, default=0, nullable=False)
    is_fallback = Column(Boolean, default=False, nullable=False)

    prediction = relationship("Prediction", back_populates="explanation")
