from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
from pathlib import Path
from backend.app.config import settings, BASE_DIR
from backend.app.database import engine, Base, SessionLocal
from backend.app.api.api_v1 import api_router
from backend.app.models.user import User
from backend.app.models.profile import DoctorProfile
from backend.app.models.appointment import AvailabilitySlot
from backend.app.models.billing import SubscriptionPlan
from backend.app.core.security import hash_password
from datetime import datetime, timedelta

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="DocRabta_AI: AI-Powered Doctor Recommendation & Healthcare Navigation Platform",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_STR)

@app.on_event("startup")
def startup_seed_defaults():
    """Seeds baseline admin account and demo doctors on initial launch."""
    db = SessionLocal()
    try:
        # 1. Admin Seed
        admin_email = "admin@qmedai.com"
        admin = db.query(User).filter(User.email == admin_email).first()
        if not admin:
            admin = User(
                email=admin_email,
                password_hash=hash_password("Admin@123456"),
                role="admin",
                is_active=True,
                is_verified=True
            )
            db.add(admin)
            db.flush()

        # 2. Subscription Plans Seed
        if db.query(SubscriptionPlan).count() == 0:
            plans = [
                SubscriptionPlan(name="Starter Free", price_pkr=0.0, max_appointments_per_month=15, features_json=["Basic appointment booking", "Electronic prescription pad", "Email support"]),
                SubscriptionPlan(name="Professional", price_pkr=4999.0, max_appointments_per_month=150, features_json=["Unlimited appointments", "Patient intake dossiers", "Clinical specialist matching", "Priority directory placement"]),
                SubscriptionPlan(name="Clinic / Group", price_pkr=14999.0, max_appointments_per_month=1000, features_json=["Multi-doctor schedule management", "Specialty discovery analytics", "Custom reporting", "24/7 dedicated account manager"])
            ]
            db.add_all(plans)
            db.flush()

        # 3. Verified Sample Doctors Seed (for booking and directory)
        doc1_email = "dr.ayesha@qmedai.com"
        if not db.query(User).filter(User.email == doc1_email).first():
            u1 = User(
                email=doc1_email,
                password_hash=hash_password("Doctor@123456"),
                role="doctor",
                is_active=True,
                is_verified=True
            )
            db.add(u1)
            db.flush()
            p1 = DoctorProfile(
                user_id=u1.id,
                full_name="Dr. Ayesha Malik",
                pmdc_number="PMDC-48921-P",
                primary_specialty="Internal Medicine",
                sub_specialties=["Infectious Disease", "General Health"],
                experience_years=12,
                city="Lahore",
                clinic_address="Doctors Hospital, Canal Bank, Lahore",
                consultation_fee=2500.0,
                consultation_modes=["video", "in_person"],
                bio="Consultant Physician with extensive background in adult internal medicine and infectious disease management.",
                verification_status="approved",
                verified_at=datetime.utcnow()
            )
            db.add(p1)
            db.flush()

            # Seed upcoming availability slots
            now = datetime.utcnow()
            for day_offset in range(1, 4):
                for hour in [10, 14, 16]:
                    slot_start = now + timedelta(days=day_offset, hours=hour - now.hour)
                    slot_end = slot_start + timedelta(minutes=30)
                    slot = AvailabilitySlot(
                        doctor_id=p1.id,
                        start_time=slot_start,
                        end_time=slot_end,
                        slot_duration_minutes=30,
                        mode="video",
                        is_booked=False
                    )
                    db.add(slot)

        doc2_email = "dr.tariq@qmedai.com"
        if not db.query(User).filter(User.email == doc2_email).first():
            u2 = User(
                email=doc2_email,
                password_hash=hash_password("Doctor@123456"),
                role="doctor",
                is_active=True,
                is_verified=True
            )
            db.add(u2)
            db.flush()
            p2 = DoctorProfile(
                user_id=u2.id,
                full_name="Dr. Tariq Mahmood",
                pmdc_number="PMDC-31849-S",
                primary_specialty="Neurology",
                sub_specialties=["Headache Disorders", "Stroke Management"],
                experience_years=15,
                city="Karachi",
                clinic_address="Aga Khan University Hospital, Stadium Road, Karachi",
                consultation_fee=3500.0,
                consultation_modes=["video"],
                bio="Senior Neurologist specializing in neurovascular conditions, migraine, and cognitive disorders.",
                verification_status="approved",
                verified_at=datetime.utcnow()
            )
            db.add(p2)
            db.flush()

            now = datetime.utcnow()
            for day_offset in range(1, 4):
                for hour in [11, 15]:
                    slot_start = now + timedelta(days=day_offset, hours=hour - now.hour)
                    slot_end = slot_start + timedelta(minutes=30)
                    slot = AvailabilitySlot(
                        doctor_id=p2.id,
                        start_time=slot_start,
                        end_time=slot_end,
                        slot_duration_minutes=30,
                        mode="video",
                        is_booked=False
                    )
                    db.add(slot)

        # 4. Ensure ongoing future availability slots for approved doctors
        now = datetime.utcnow()
        for doc in db.query(DoctorProfile).filter(DoctorProfile.verification_status == "approved").all():
            unbooked_future_count = db.query(AvailabilitySlot).filter(
                AvailabilitySlot.doctor_id == doc.id,
                AvailabilitySlot.is_booked == False,
                AvailabilitySlot.start_time > now
            ).count()
            if unbooked_future_count < 10:
                hours_mins = [(9, 30), (10, 30), (11, 30), (14, 0), (15, 30), (17, 0), (18, 30)]
                modes = doc.consultation_modes or ["video", "in_person"]
                for day_offset in range(1, 15):
                    target_date = now + timedelta(days=day_offset)
                    for idx, (h, m) in enumerate(hours_mins):
                        slot_start = datetime(target_date.year, target_date.month, target_date.day, h, m)
                        slot_end = slot_start + timedelta(minutes=30)
                        mode = modes[idx % len(modes)]
                        slot = AvailabilitySlot(
                            doctor_id=doc.id,
                            start_time=slot_start,
                            end_time=slot_end,
                            slot_duration_minutes=30,
                            mode=mode,
                            is_booked=False
                        )
                        db.add(slot)

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Startup seed notice: {e}")
    finally:
        db.close()

# Mount frontend production build if available
frontend_dist = BASE_DIR / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return {
            "service": "DocRabta_AI Platform API",
            "version": settings.VERSION,
            "docs": "/docs",
            "status": "online"
        }
