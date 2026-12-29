from threading import Lock
from typing import Any, Dict

from backend.app.ai_engine.model_clients import DISCLAIMER, SUPPORTED_SPECIALTIES

MODEL_ID = "ekim1394/symptom-to-specialty-setfit"
MODEL_REVISION = "a86b593f393645c710ccb4900c651d84ab4dd890"

MODEL_LABELS = (
    "Audiology",
    "Bariatrics",
    "Behavioral Health",
    "Dermatology",
    "Diabetes and Endocrinology",
    "Ear Nose and Throat Otolaryngology",
    "Gastroenterology",
    "Gynecology",
    "Heart and Vascular",
    "Neonatology",
    "Neurosurgery",
    "Ophthalmology",
    "Orthopedics",
    "Pain Management",
    "Pulmonology",
    "Rheumatology Immunology and Allergy",
    "Sleep Center",
    "Sports Medicine",
    "Urology",
    "Wound Care",
)

LABEL_TO_SPECIALTY = {
    "Audiology": "ENT",
    "Bariatrics": "General Physician",
    "Behavioral Health": "General Physician",
    "Dermatology": "Dermatology",
    "Diabetes and Endocrinology": "General Physician",
    "Ear Nose and Throat Otolaryngology": "ENT",
    "Gastroenterology": "Gastroenterology",
    "Gynecology": "Gynecology",
    "Heart and Vascular": "Cardiology",
    "Neonatology": "Pediatrics",
    "Neurosurgery": "General Physician",
    "Ophthalmology": "General Physician",
    "Orthopedics": "Orthopedics",
    "Pain Management": "General Physician",
    "Pulmonology": "Pulmonology",
    "Rheumatology Immunology and Allergy": "General Physician",
    "Sleep Center": "General Physician",
    "Sports Medicine": "Orthopedics",
    "Urology": "General Physician",
    "Wound Care": "Dermatology",
}

_model = None
_model_lock = Lock()


def _load_model() -> Any:
    try:
        from setfit import SetFitModel
    except ImportError as exc:
        raise RuntimeError(
            "The local specialty model requires optional dependencies; "
            "install them with `python -m pip install -r requirements-ai.txt`."
        ) from exc

    return SetFitModel.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        labels=list(MODEL_LABELS),
        trust_remote_code=False,
    )


def _get_model() -> Any:
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                _model = _load_model()
    return _model


def analyze_with_local_model(text: str) -> Dict[str, Any]:
    model = _get_model()
    raw_probabilities = model.predict_proba([text])
    if hasattr(raw_probabilities, "tolist"):
        raw_probabilities = raw_probabilities.tolist()
    if (
        not isinstance(raw_probabilities, list)
        or len(raw_probabilities) != 1
        or not isinstance(raw_probabilities[0], list)
        or len(raw_probabilities[0]) != len(MODEL_LABELS)
    ):
        raise ValueError(f"{MODEL_ID} returned invalid class probabilities.")

    specialty_scores = {specialty: 0.0 for specialty in SUPPORTED_SPECIALTIES}
    for label, probability in zip(MODEL_LABELS, raw_probabilities[0]):
        if isinstance(probability, bool) or not isinstance(probability, (int, float)):
            raise ValueError(f"{MODEL_ID} returned an invalid class probability.")
        if not 0.0 <= probability <= 1.0:
            raise ValueError(f"{MODEL_ID} returned an invalid class probability.")
        specialty_scores[LABEL_TO_SPECIALTY[label]] += float(probability)

    top_candidates = [
        {"specialty": specialty, "confidence": confidence}
        for specialty, confidence in sorted(
            specialty_scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )[:3]
        if confidence > 0
    ]
    if not top_candidates:
        raise ValueError(f"{MODEL_ID} did not return any usable specialty scores.")

    return {
        "specialty": top_candidates[0]["specialty"],
        "specialty_confidence": top_candidates[0]["confidence"],
        "top_candidates": top_candidates,
        "urgency": "needs_medical_attention",
        "red_flags": [],
        "model_version": f"{MODEL_ID}@{MODEL_REVISION}",
        "disclaimer": DISCLAIMER,
    }
