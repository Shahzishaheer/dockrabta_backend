import pytest

from backend.app.ai_engine import local_specialty_model


class FakeModel:
    def __init__(self, probabilities):
        self.probabilities = probabilities
        self.inputs = []

    def predict_proba(self, texts):
        self.inputs.extend(texts)
        return [self.probabilities]


def test_local_model_maps_labels_to_supported_specialties(monkeypatch):
    assert set(local_specialty_model.LABEL_TO_SPECIALTY) == set(
        local_specialty_model.MODEL_LABELS
    )
    assert set(local_specialty_model.LABEL_TO_SPECIALTY.values()) <= set(
        local_specialty_model.SUPPORTED_SPECIALTIES
    )

    probabilities = [0.0] * len(local_specialty_model.MODEL_LABELS)
    probabilities[3] = 0.55
    probabilities[12] = 0.25
    model = FakeModel(probabilities)
    monkeypatch.setattr(local_specialty_model, "_get_model", lambda: model)

    result = local_specialty_model.analyze_with_local_model("rash and itchy skin")

    assert model.inputs == ["rash and itchy skin"]
    assert result["specialty"] == "Dermatology"
    assert result["top_candidates"][:2] == [
        {"specialty": "Dermatology", "confidence": 0.55},
        {"specialty": "Orthopedics", "confidence": 0.25},
    ]
    assert result["model_version"].startswith(local_specialty_model.MODEL_ID + "@")


def test_local_model_rejects_invalid_probability_shape(monkeypatch):
    monkeypatch.setattr(
        local_specialty_model,
        "_get_model",
        lambda: FakeModel([0.5]),
    )

    with pytest.raises(ValueError, match="invalid class probabilities"):
        local_specialty_model.analyze_with_local_model("headache")
