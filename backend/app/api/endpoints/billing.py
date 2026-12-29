import uuid
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Header, status
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.billing import SubscriptionPlan, Subscription, PaymentTransaction
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.billing import ManualPaymentUploadRequest

router = APIRouter()

@router.get("/plans")
def get_subscription_plans(db: Session = Depends(get_db)):
    plans = db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active == True).all()
    if not plans:
        # Seed default tiers if none exist
        default_plans = [
            SubscriptionPlan(name="Starter Free", price_pkr=0.0, max_appointments_per_month=15, features_json=["Basic appointment booking", "Electronic prescription pad", "Email support"]),
            SubscriptionPlan(name="Professional", price_pkr=4999.0, max_appointments_per_month=150, features_json=["Unlimited appointments", "Patient intake dossiers", "Clinical specialist matching", "Priority directory placement"]),
            SubscriptionPlan(name="Clinic / Group", price_pkr=14999.0, max_appointments_per_month=1000, features_json=["Multi-doctor schedule management", "Specialty discovery analytics", "Custom reporting", "24/7 dedicated account manager"])
        ]
        db.add_all(default_plans)
        db.commit()
        plans = db.query(SubscriptionPlan).filter(SubscriptionPlan.is_active == True).all()

    return [
        {
            "id": p.id,
            "name": p.name,
            "price_pkr": p.price_pkr,
            "billing_cycle": p.billing_cycle,
            "max_appointments_per_month": p.max_appointments_per_month,
            "features_json": p.features_json
        } for p in plans
    ]

@router.get("/my-subscription")
def get_my_subscription(
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    sub = db.query(Subscription).filter(
        Subscription.doctor_id == profile.id
    ).order_by(Subscription.created_at.desc()).first()

    if not sub:
        # Default starter subscription
        plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.name.like("%Starter%")).first()
        if not plan:
            plan = db.query(SubscriptionPlan).first()
        sub = Subscription(
            doctor_id=profile.id,
            plan_id=plan.id,
            status="active",
            current_period_start=datetime.utcnow(),
            current_period_end=datetime.utcnow() + timedelta(days=365)
        )
        db.add(sub)
        db.commit()
        db.refresh(sub)

    return {
        "id": sub.id,
        "doctor_id": sub.doctor_id,
        "plan_name": sub.plan.name if sub.plan else "Standard",
        "status": sub.status,
        "current_period_start": sub.current_period_start.isoformat(),
        "current_period_end": sub.current_period_end.isoformat()
    }

@router.post("/manual-transfer")
def upload_manual_payment(
    req: ManualPaymentUploadRequest,
    current_user: User = Depends(require_role(["doctor"])),
    db: Session = Depends(get_db)
):
    """Submits manual bank transfer screenshot/reference; marks subscription pending review (AT-020)."""
    profile = current_user.doctor_profile
    if not profile:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")

    idempotency_key = f"txn_{req.transaction_reference}_{profile.id}"
    existing = db.query(PaymentTransaction).filter(PaymentTransaction.idempotency_key == idempotency_key).first()
    if existing:
        raise HTTPException(status_code=400, detail="This transaction reference has already been submitted.")

    txn = PaymentTransaction(
        doctor_id=profile.id,
        amount_pkr=req.amount_pkr,
        method="manual_bank_transfer",
        gateway_reference=req.transaction_reference,
        idempotency_key=idempotency_key,
        status="pending"
    )
    db.add(txn)

    # Update doctor's subscription to pending manual verification
    sub = db.query(Subscription).filter(Subscription.doctor_id == profile.id).first()
    if sub:
        sub.status = "pending_manual_verification"
        sub.plan_id = req.plan_id
    else:
        sub = Subscription(
            doctor_id=profile.id,
            plan_id=req.plan_id,
            status="pending_manual_verification",
            current_period_start=datetime.utcnow(),
            current_period_end=datetime.utcnow() + timedelta(days=30)
        )
        db.add(sub)

    db.commit()
    return {
        "message": "Payment slip submitted for administrative verification. Your subscription upgrade will activate upon confirmation.",
        "status": "pending_manual_verification"
    }

@router.post("/webhooks/{provider}")
def payment_webhook(
    provider: str,
    payload: dict,
    x_idempotency_key: str = Header(...),
    db: Session = Depends(get_db)
):
    """Idempotent payment webhook with replay protection (AT-021)."""
    existing_txn = db.query(PaymentTransaction).filter(
        PaymentTransaction.idempotency_key == x_idempotency_key
    ).first()

    if existing_txn:
        # Replay detected: safely ignore duplicate action
        return {"status": "ignored_duplicate", "message": "Transaction already recorded."}

    # Record new verified transaction
    txn = PaymentTransaction(
        doctor_id=payload.get("doctor_id", "system"),
        amount_pkr=payload.get("amount", 0.0),
        method=f"webhook_{provider}",
        gateway_reference=payload.get("gateway_ref", "auto"),
        idempotency_key=x_idempotency_key,
        status="verified"
    )
    db.add(txn)
    db.commit()

    return {"status": "processed", "message": "Webhook processed successfully."}
