from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from backend.app.database import get_db
from backend.app.models.directory import DoctorContactListing
from backend.app.services.recommendation_service import recommendation_service

router = APIRouter()

@router.get("/live")
def liveness():
    return {"status": "ok", "service": "DocRabta_AI Doctor Discovery & Navigation API"}

@router.get("/ready")
def readiness(db: Session = Depends(get_db)):
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    doctor_listings_count = (
        db.query(DoctorContactListing).count()
        if db_ok else 0
    )

    return {
        "status": "ready" if (db_ok and recommendation_service.is_loaded) else "degraded",
        "database": "connected" if db_ok else "error",
        "specialty_intent_engine": "loaded" if recommendation_service.is_loaded else "offline",
        "doctor_directory_source": "database_contact_listings",
        "total_doctor_listings": doctor_listings_count,
    }
