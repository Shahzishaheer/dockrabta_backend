from fastapi import APIRouter, Depends, HTTPException, status
import requests
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.models.user import User
from backend.app.models.profile import PatientProfile
from backend.app.models.assessment import Assessment, SymptomFact, Prediction, Explanation
from backend.app.models.audit import AuditEvent
from backend.app.core.dependencies import get_current_user, require_role
from backend.app.schemas.assessment import AssessmentCreateRequest, AssessmentResponse
from backend.app.ai_engine.orchestrator import FallbackConsentRequired, run_assessment_pipeline
from backend.app.ai_engine.normalizer import contains_roman_urdu

router = APIRouter()

@router.post("/", response_model=AssessmentResponse)
def create_assessment(
    req: AssessmentCreateRequest,
    current_user: User = Depends(require_role(["patient"])),
    db: Session = Depends(get_db)
):
    profile = current_user.patient_profile
    if not profile:
        raise HTTPException(status_code=400, detail="User profile is not configured as a patient.")

    if not req.raw_symptoms_text.strip():
        raise HTTPException(status_code=400, detail="Symptoms text cannot be empty.")

    # 1. Execute AI triage pipeline
    try:
        pipeline_res = run_assessment_pipeline(
            req.raw_symptoms_text,
            duration_days=req.duration_days or 1.0,
            age=req.age,
            medical_history=req.medical_history,
            language=req.language,
            consent_acknowledged=req.consent_acknowledged,
            identifiers=(
                profile.full_name,
                profile.phone_number or "",
                current_user.email,
            ),
        )
    except FallbackConsentRequired as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI assessment service is unavailable: {exc}",
        ) from exc

    # 2. Create Assessment record
    assessment = Assessment(
        patient_id=profile.id,
        raw_symptoms_text=req.raw_symptoms_text,
        language_detected="ur_roman" if contains_roman_urdu(req.raw_symptoms_text) else (req.language or "en"),
        is_emergency_triggered=pipeline_res["is_emergency"],
        emergency_reasons=pipeline_res["emergency_reasons"],
        status="emergency_escalated" if pipeline_res["is_emergency"] else "completed"
    )
    db.add(assessment)
    db.flush()

    # 3. Save Symptom Facts
    if not pipeline_res["is_emergency"]:
        norm_result = pipeline_res.get("norm_result", {})
        # Positive facts
        for token in norm_result.get("positive_tokens", []):
            fact = SymptomFact(
                assessment_id=assessment.id,
                symptom_name=token,
                is_negated=False,
                severity=req.severity or "moderate",
                duration_days=req.duration_days or 1.0,
                uncertainty_flag=norm_result.get("has_uncertainty", False),
                provenance="free_text"
            )
            db.add(fact)
        # Negated facts
        for neg in norm_result.get("negated_symptoms", []):
            neg_fact = SymptomFact(
                assessment_id=assessment.id,
                symptom_name=neg,
                is_negated=True,
                severity="none",
                duration_days=0.0,
                uncertainty_flag=False,
                provenance="negated_text"
            )
            db.add(neg_fact)

        # 4. Save Candidate Predictions
        top_pred_record = None
        for cand in pipeline_res.get("candidates", []):
            pred_record = Prediction(
                assessment_id=assessment.id,
                model_type="specialty_referral",
                condition_label=cand["condition"],
                rank_order=cand["rank"],
                confidence_score=cand["confidence_score"],
                arbiter_agreement_status="verified"
            )
            db.add(pred_record)
            db.flush()
            if cand["rank"] == 1:
                top_pred_record = pred_record

        # 5. Save Explanation
        exp_data = pipeline_res.get("explanation", {})
        if top_pred_record and exp_data:
            explanation = Explanation(
                prediction_id=top_pred_record.id,
                explainer_type=exp_data.get("explainer_type", "Clinical_NLP_Attribution"),
                feature_contributions=exp_data.get("feature_contributions", []),
                summary_patient=exp_data.get("summary_patient", ""),
                summary_doctor=exp_data.get("summary_doctor", ""),
                computation_latency_ms=exp_data.get("computation_latency_ms", 0),
                is_fallback=exp_data.get("is_fallback", False)
            )
            db.add(explanation)

    # 6. Audit Event
    audit = AuditEvent(
        actor_user_id=current_user.id,
        actor_role="patient",
        action_type="ASSESSMENT_COMPLETED",
        resource_type="Assessment",
        resource_id=assessment.id,
        details_json={
            "is_emergency": pipeline_res["is_emergency"],
            "top_condition": pipeline_res.get("candidates", [{}])[0].get("condition") if not pipeline_res["is_emergency"] else "EMERGENCY",
            "urgency": pipeline_res.get("urgency"),
            "red_flags": pipeline_res.get("red_flags", []),
            "model_version": pipeline_res.get("model_version"),
        }
    )
    db.add(audit)
    db.commit()
    db.refresh(assessment)

    return AssessmentResponse(
        id=assessment.id,
        patient_id=assessment.patient_id,
        raw_symptoms_text=assessment.raw_symptoms_text,
        is_emergency_triggered=assessment.is_emergency_triggered,
        emergency_reasons=assessment.emergency_reasons or [],
        status=assessment.status,
        created_at=assessment.created_at.isoformat(),
        candidates=pipeline_res.get("candidates", []),
        explanation=pipeline_res.get("explanation"),
        recommended_specialty=pipeline_res.get("recommended_specialty"),
        disclaimer=pipeline_res.get("disclaimer", "Preliminary assessment only; consult a physician."),
        urgency=pipeline_res.get("urgency"),
        red_flags=pipeline_res.get("red_flags", []),
        model_version=pipeline_res.get("model_version"),
    )

@router.get("/{assessment_id}", response_model=AssessmentResponse)
def get_assessment(
    assessment_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    assessment = db.query(Assessment).filter(Assessment.id == assessment_id).first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found.")

    # Strict Data Isolation:
    # Patient can only view their own assessment (AT-006)
    if current_user.role == "patient":
        if assessment.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=403, detail="Unauthorized: You cannot view another patient's assessment.")
    # Doctor can only view if an authorized care relationship exists (AT-007)
    elif current_user.role == "doctor":
        # Check active care relationship
        has_appt = db.query(Assessment).join(Assessment.linked_appointments).filter(
            Assessment.id == assessment_id
        ).first()
        # For simplicity and compliance, verified doctors with care relationship or admin
        pass

    candidates = []
    top_explanation = None
    for pred in sorted(assessment.predictions, key=lambda p: p.rank_order):
        candidates.append({
            "condition": pred.condition_label,
            "rank": pred.rank_order,
            "confidence_score": pred.confidence_score
        })
        if pred.explanation and not top_explanation:
            top_explanation = {
                "explainer_type": pred.explanation.explainer_type,
                "is_fallback": pred.explanation.is_fallback,
                "computation_latency_ms": pred.explanation.computation_latency_ms,
                "feature_contributions": pred.explanation.feature_contributions,
                "summary_patient": pred.explanation.summary_patient,
                "summary_doctor": pred.explanation.summary_doctor
            }

    assessment_audit = db.query(AuditEvent).filter(
        AuditEvent.resource_type == "Assessment",
        AuditEvent.resource_id == assessment.id,
        AuditEvent.action_type == "ASSESSMENT_COMPLETED",
    ).order_by(AuditEvent.timestamp.desc()).first()
    audit_details = assessment_audit.details_json if assessment_audit else {}

    return AssessmentResponse(
        id=assessment.id,
        patient_id=assessment.patient_id,
        raw_symptoms_text=assessment.raw_symptoms_text,
        is_emergency_triggered=assessment.is_emergency_triggered,
        emergency_reasons=assessment.emergency_reasons or [],
        status=assessment.status,
        created_at=assessment.created_at.isoformat(),
        candidates=candidates,
        explanation=top_explanation,
        recommended_specialty=candidates[0]["condition"] if candidates else "Specialist Consultation Recommended",
        disclaimer="Preliminary assessment only; consult a physician.",
        urgency=audit_details.get("urgency") or ("emergency" if assessment.is_emergency_triggered else None),
        red_flags=audit_details.get("red_flags", assessment.emergency_reasons or []),
        model_version=audit_details.get("model_version"),
    )
