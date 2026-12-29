import logging
from typing import Dict, Any, Optional
from backend.app.ai_engine.red_flags import check_emergency_red_flags
from backend.app.ai_engine.normalizer import contains_roman_urdu, extract_and_normalize_symptoms
from backend.app.ai_engine.model_clients import (
    SPECIALTY_ALIASES,
    SUPPORTED_SPECIALTIES,
    analyze_with_fallback,
    analyze_with_primary_model,
)
from backend.app.ai_engine.local_specialty_model import analyze_with_local_model
from backend.app.config import settings
from backend.app.services.recommendation_service import (
    recommendation_service,
    SPECIALTY_CATALOG,
)

logger = logging.getLogger("qmedai.orchestrator")

class FallbackConsentRequired(ValueError):
    pass


def _format_model_result(
    result: Dict[str, Any],
    is_fallback: bool,
    fallback_provider: Optional[str] = None,
) -> Dict[str, Any]:
    candidates = [
        {
            "condition": candidate["specialty"],
            "rank": rank,
            "confidence_score": candidate["confidence"],
        }
        for rank, candidate in enumerate(result["top_candidates"], start=1)
    ]
    specialty = result["specialty"]
    return {
        "is_emergency": False,
        "emergency_reasons": [],
        "status": "completed",
        "normalized_query": "",
        "norm_result": {},
        "candidates": candidates,
        "explanation": {
            "explainer_type": (
                f"{fallback_provider.title()}_Fallback" if is_fallback and fallback_provider
                else "Primary_ML_Model"
            ),
            "feature_contributions": [],
            "summary_patient": f"Based on your reported symptoms, {specialty} consultation may be appropriate.",
            "summary_doctor": f"Specialty referral returned by {result['model_version']}.",
            "computation_latency_ms": 0,
            "is_fallback": is_fallback,
        },
        "recommended_specialty": specialty,
        "urgency": result["urgency"],
        "red_flags": result["red_flags"],
        "model_version": result["model_version"],
        "disclaimer": result["disclaimer"],
    }


def _canonical_specialty(value: Optional[str]) -> str:
    for specialty in SUPPORTED_SPECIALTIES:
        if value == specialty or value in SPECIALTY_ALIASES.get(specialty, ()):
            return specialty
    return "General Physician"


def run_assessment_pipeline(
    raw_symptoms_text: str,
    duration_days: float = 1.0,
    age: Optional[int] = None,
    medical_history: Optional[str] = None,
    language: Optional[str] = None,
    consent_acknowledged: bool = True,
    identifiers: tuple[str, ...] = (),
) -> Dict[str, Any]:
    """
    Intelligent Healthcare Navigation & Clinical Specialist Referral Pipeline.
    
    1. Deterministic Emergency Red Flag Screening (1122 protocol).
    2. Bilingual Symptom Normalization (English & Roman Urdu).
    3. Natural Language Clinical Specialty Mapping to PMDC-verified departments.
    4. Transparent clinical explanation for patient guidance.
    """
    # Step 1: Emergency Red Flag Screening
    is_emergency, emergency_reasons = check_emergency_red_flags(raw_symptoms_text)
    if is_emergency:
        return {
            "is_emergency": True,
            "emergency_reasons": emergency_reasons,
            "status": "emergency_escalated",
            "message": "EMERGENCY ALERT: One or more reported symptoms suggest a potentially critical condition requiring immediate emergency evaluation. Please call Rescue 1122 immediately or proceed to the nearest emergency trauma center.",
            "normalized_query": "",
            "candidates": [
                {
                    "condition": "Emergency Department / Acute Care",
                    "rank": 1,
                    "confidence_score": 1.0
                }
            ],
            "explanation": {
                "explainer_type": "Deterministic_Safety_Gate",
                "feature_contributions": [
                    {"feature": r, "weight": 1.0, "direction": "positive"} for r in emergency_reasons
                ],
                "summary_patient": "Critical emergency symptoms detected requiring immediate hospital intervention.",
                "summary_doctor": f"Emergency red flags triggered: {'; '.join(emergency_reasons)}",
                "computation_latency_ms": 1,
                "is_fallback": False
            },
            "recommended_specialty": "Emergency Medicine / Acute Care",
            "disclaimer": "Emergency symptoms detected. Call Rescue 1122 now or go to the nearest emergency department.",
            "urgency": "emergency",
            "red_flags": emergency_reasons,
            "model_version": "deterministic-safety-gate",
        }

    is_roman_urdu = language == "ur_roman" or contains_roman_urdu(raw_symptoms_text)
    if settings.AI_LOCAL_SPECIALTY_MODEL:
        norm_result = extract_and_normalize_symptoms(raw_symptoms_text)
        model_text = (
            norm_result["clean_query"] or raw_symptoms_text
            if is_roman_urdu
            else raw_symptoms_text
        )
        result = _format_model_result(
            analyze_with_local_model(model_text),
            is_fallback=False,
        )
        result["normalized_query"] = model_text
        result["norm_result"] = norm_result
        return result

    if settings.AI_MODEL_SERVICE_URL:
        fallback_provider = settings.AI_FALLBACK_PROVIDER.strip().lower()
        payload = {
            "text": raw_symptoms_text,
            "duration": f"{duration_days:g} days",
            "age": age,
            "language": "ur_roman" if is_roman_urdu else "en",
            "consent": consent_acknowledged,
        }
        if is_roman_urdu:
            if not consent_acknowledged:
                raise FallbackConsentRequired("Consent is required for the external AI fallback.")
            return _format_model_result(
                analyze_with_fallback(
                    fallback_provider,
                    {**payload, "medical_history": medical_history},
                    identifiers=identifiers,
                ),
                is_fallback=True,
                fallback_provider=fallback_provider,
            )

        model_result = analyze_with_primary_model(payload)
        if model_result["specialty_confidence"] < 0.70:
            if not consent_acknowledged:
                raise FallbackConsentRequired("Consent is required for the external AI fallback.")
            model_result = analyze_with_fallback(
                fallback_provider,
                {**payload, "medical_history": medical_history},
                identifiers=identifiers,
            )
            return _format_model_result(
                model_result,
                is_fallback=True,
                fallback_provider=fallback_provider,
            )
        return _format_model_result(model_result, is_fallback=False)

    # Step 2: NLP Normalization & Roman Urdu Resolution
    norm_result = extract_and_normalize_symptoms(raw_symptoms_text)
    clean_query = norm_result["clean_query"] or raw_symptoms_text.lower()

    # Step 3: Natural Language Clinical Specialty Discovery
    parsed_intent = recommendation_service.parse_natural_language_query(clean_query)
    matched_specialty = _canonical_specialty(parsed_intent.get("matched_specialty"))
    matched_display = matched_specialty
    confidence = parsed_intent.get("confidence_score") or 0.0

    # Build candidates from catalog matches
    candidates = []
    candidates.append({
        "condition": matched_specialty,
        "rank": 1,
        "confidence_score": confidence
    })

    # Add secondary specialty options if available
    for match in parsed_intent.get("all_matches", [])[1:]:
        secondary_specialty = _canonical_specialty(match["specialty"])
        if secondary_specialty == matched_specialty or any(
            candidate["condition"] == secondary_specialty for candidate in candidates
        ):
            continue
        candidates.append({
            "condition": secondary_specialty,
            "rank": len(candidates) + 1,
            "confidence_score": max(0.0, confidence - 0.2)
        })
        if len(candidates) == 3:
            break

    # Step 4: Transparent Clinical Feature Attribution (Deterministic NLP)
    feature_contributions = []
    for token in norm_result.get("positive_tokens", [])[:6]:
        feature_contributions.append({
            "feature": token,
            "weight": 0.35,
            "direction": "positive"
        })

    explanation = {
        "explainer_type": "Clinical_NLP_Attribution",
        "feature_contributions": feature_contributions,
        "summary_patient": f"Based on your reported symptoms, consultation with a {matched_display} is recommended.",
        "summary_doctor": f"Clinical referral matched to {matched_specialty}. Extracted features: {', '.join(norm_result.get('positive_tokens', []))}.",
        "computation_latency_ms": 3,
        "is_fallback": False
    }

    return {
        "is_emergency": False,
        "emergency_reasons": [],
        "status": "completed",
        "normalized_query": clean_query,
        "norm_result": norm_result,
        "candidates": candidates,
        "explanation": explanation,
        "recommended_specialty": matched_specialty,
        "urgency": "needs_medical_attention",
        "red_flags": [],
        "model_version": "legacy-rule-router",
        "parsed_intent": parsed_intent,
        "disclaimer": "This is an intelligent healthcare navigation guidance tool, not a definitive diagnosis. Please consult a licensed PMDC specialist."
    }
