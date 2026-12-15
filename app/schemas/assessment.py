from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field

class AssessmentCreateRequest(BaseModel):
    raw_symptoms_text: str = Field(min_length=1, max_length=5000)
    duration_days: Optional[float] = Field(default=1.0, ge=1, le=365)
    severity: Optional[str] = "moderate"
    consent_acknowledged: bool = False
    age: Optional[int] = Field(default=None, ge=0, le=120)
    medical_history: Optional[str] = Field(default=None, max_length=2000)
    language: Optional[Literal["en", "ur_roman"]] = None

class PredictionItemResponse(BaseModel):
    condition: str
    rank: int
    confidence_score: float

class ExplanationResponse(BaseModel):
    explainer_type: str
    is_fallback: bool
    computation_latency_ms: int
    feature_contributions: List[Dict[str, Any]]
    summary_patient: str
    summary_doctor: str

class AssessmentResponse(BaseModel):
    id: str
    patient_id: str
    raw_symptoms_text: str
    is_emergency_triggered: bool
    emergency_reasons: List[str]
    status: str
    created_at: str
    candidates: List[PredictionItemResponse] = []
    explanation: Optional[ExplanationResponse] = None
    recommended_specialty: Optional[str] = None
    disclaimer: str
    urgency: Optional[str] = None
    red_flags: List[str] = []
    model_version: Optional[str] = None

    class Config:
        from_attributes = True
