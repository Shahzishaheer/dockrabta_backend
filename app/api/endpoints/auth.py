from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.profile import PatientProfile, DoctorProfile
from backend.app.models.audit import AuditEvent
from backend.app.core.security import hash_password, verify_password, create_access_token
from backend.app.core.dependencies import get_current_user
from backend.app.schemas.auth import UserRegister, UserLogin, TokenResponse, UserResponse, PasswordResetRequest

router = APIRouter()

@router.post("/register", response_model=TokenResponse)
def register(req: UserRegister, db: Session = Depends(get_db)):
    # Check if email exists
    existing = db.query(User).filter(User.email == req.email.lower()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email address already exists."
        )

    if req.role not in ["patient", "doctor"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Role must be either 'patient' or 'doctor'."
        )

    # Create User
    new_user = User(
        email=req.email.lower(),
        password_hash=hash_password(req.password),
        role=req.role,
        is_active=True,
        is_verified=(req.role == "patient")  # Patients active immediately, doctors verified later
    )
    db.add(new_user)
    db.flush()

    # Create associated profile
    if req.role == "patient":
        profile = PatientProfile(
            user_id=new_user.id,
            full_name=req.full_name,
            phone_number=req.phone_number,
            gender=req.gender,
            date_of_birth=req.date_of_birth,
            city=req.city or "Lahore"
        )
        db.add(profile)
    elif req.role == "doctor":
        profile = DoctorProfile(
            user_id=new_user.id,
            full_name=req.full_name,
            pmdc_number=req.pmdc_number or f"PMDC-{new_user.id[:8].upper()}",
            primary_specialty=req.specialty or "General Physician",
            experience_years=req.experience_years or 1,
            city=req.city or "Lahore",
            clinic_address=req.clinic_address or f"{req.city or 'Lahore'} Healthcare Clinic",
            consultation_fee=req.consultation_fee or 2000.0,
            consultation_modes=req.consultation_modes or ["in_person", "video"],
            bio=req.bio or f"Licensed physician specializing in {req.specialty or 'General Physician'}.",
            verification_status="under_review"
        )
        db.add(profile)

    # Log audit event
    audit = AuditEvent(
        actor_user_id=new_user.id,
        actor_role=new_user.role,
        action_type="USER_REGISTERED",
        resource_type="User",
        resource_id=new_user.id,
        details_json={"email": new_user.email, "role": new_user.role}
    )
    db.add(audit)
    db.commit()

    # Generate Token
    token = create_access_token({"sub": new_user.id, "role": new_user.role})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=new_user.role,
        user_id=new_user.id,
        full_name=req.full_name
    )

@router.post("/login", response_model=TokenResponse)
def login(req: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive or suspended. Please contact support."
        )

    # Get full name
    full_name = user.email
    if user.patient_profile:
        full_name = user.patient_profile.full_name
    elif user.doctor_profile:
        full_name = user.doctor_profile.full_name

    # Record login audit
    audit = AuditEvent(
        actor_user_id=user.id,
        actor_role=user.role,
        action_type="USER_LOGIN",
        resource_type="User",
        resource_id=user.id,
        details_json={"email": user.email}
    )
    db.add(audit)
    db.commit()

    token = create_access_token({"sub": user.id, "role": user.role})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        role=user.role,
        user_id=user.id,
        full_name=full_name
    )

@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    full_name = current_user.email
    verification_status = "approved" if current_user.role == "patient" else "under_review"
    
    if current_user.patient_profile:
        full_name = current_user.patient_profile.full_name
    elif current_user.doctor_profile:
        full_name = current_user.doctor_profile.full_name
        verification_status = current_user.doctor_profile.verification_status

    return {
        "id": current_user.id,
        "email": current_user.email,
        "role": current_user.role,
        "full_name": full_name,
        "is_active": current_user.is_active,
        "is_verified": current_user.is_verified,
        "verification_status": verification_status
    }

@router.post("/forgot-password")
def forgot_password(req: PasswordResetRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    return {
        "message": "If an account exists with this email, password reset instructions have been generated.",
        "success": True
    }
