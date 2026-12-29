from typing import Optional, List
from pydantic import BaseModel

class SubscriptionPlanResponse(BaseModel):
    id: str
    name: str
    price_pkr: float
    billing_cycle: str
    max_appointments_per_month: int
    features_json: List[str]
    is_active: bool

    class Config:
        from_attributes = True

class SubscriptionResponse(BaseModel):
    id: str
    doctor_id: str
    plan: SubscriptionPlanResponse
    status: str
    current_period_start: str
    current_period_end: str

    class Config:
        from_attributes = True

class ManualPaymentUploadRequest(BaseModel):
    plan_id: str
    amount_pkr: float
    bank_name: str
    transaction_reference: str
    notes: Optional[str] = None
