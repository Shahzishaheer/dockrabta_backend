from fastapi import APIRouter
from backend.app.api.endpoints import (
    auth,
    patient,
    assessment,
    specialists,
    appointments,
    doctor,
    clinical,
    billing,
    admin,
    health,
    recommendations
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(patient.router, prefix="/patient", tags=["Patient Portal"])
api_router.include_router(assessment.router, prefix="/assessments", tags=["Symptom Assessment"])
api_router.include_router(recommendations.router, prefix="/recommendations", tags=["Doctor Recommendations"])
api_router.include_router(specialists.router, prefix="/specialists", tags=["Specialists Directory"])
api_router.include_router(appointments.router, prefix="/appointments", tags=["Appointments"])
api_router.include_router(doctor.router, prefix="/doctor", tags=["Doctor Portal"])
api_router.include_router(clinical.router, prefix="/clinical", tags=["Clinical Dossiers & Prescriptions"])
api_router.include_router(billing.router, prefix="/billing", tags=["Subscriptions & Billing"])
api_router.include_router(admin.router, prefix="/admin", tags=["Platform Governance"])
api_router.include_router(health.router, prefix="/health", tags=["System Health"])
