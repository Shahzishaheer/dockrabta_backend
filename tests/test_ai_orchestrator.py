from backend.app.ai_engine import orchestrator
import json

from backend.app.ai_engine import model_clients
from backend.app.ai_engine.model_clients import (
    SUPPORTED_SPECIALTIES,
    _fallback_payload,
    _remove_identifiers,
    _validate_result,
)


def _model_result(confidence=0.9):
    return {
        "specialty": "ENT",
        "specialty_confidence": confidence,
        "top_candidates": [{"specialty": "ENT", "confidence": confidence}],
        "urgency": "needs_medical_attention",
        "red_flags": [],
        "model_version": "test-model",
        "disclaimer": "AI-assisted guidance; not a diagnosis.",
    }


def test_roman_urdu_uses_grok_without_calling_english_model(monkeypatch):
    monkeypatch.setattr(orchestrator.settings, "AI_MODEL_SERVICE_URL", "http://model")
    monkeypatch.setattr(orchestrator.settings, "AI_FALLBACK_PROVIDER", "grok")
    grok_calls = []
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        lambda provider, payload, **kwargs: grok_calls.append((provider, payload)) or _model_result(),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_primary_model",
        lambda payload: (_ for _ in ()).throw(AssertionError("English model called")),
    )

    result = orchestrator.run_assessment_pipeline(
        "bukhar aur gala kharab",
        age=22,
        medical_history="asthma",
        language="ur_roman",
    )

    assert result["recommended_specialty"] == "ENT"
    assert result["explanation"]["is_fallback"] is True
    assert grok_calls[0][0] == "grok"


def test_roman_urdu_uses_configured_gemini_fallback(monkeypatch):
    monkeypatch.setattr(orchestrator.settings, "AI_MODEL_SERVICE_URL", "http://model")
    monkeypatch.setattr(orchestrator.settings, "AI_FALLBACK_PROVIDER", "gemini")
    fallback_calls = []
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        lambda provider, payload, **kwargs: fallback_calls.append((provider, payload)) or _model_result(),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_primary_model",
        lambda payload: (_ for _ in ()).throw(AssertionError("English model called")),
    )

    result = orchestrator.run_assessment_pipeline(
        "bukhar aur gala kharab",
        medical_history="asthma",
        language="ur_roman",
    )

    assert fallback_calls[0][0] == "gemini"
    assert fallback_calls[0][1]["medical_history"] == "asthma"
    assert result["explanation"]["explainer_type"] == "Gemini_Fallback"


def test_low_primary_confidence_uses_grok_and_limits_primary_payload(monkeypatch):
    monkeypatch.setattr(orchestrator.settings, "AI_MODEL_SERVICE_URL", "http://model")
    monkeypatch.setattr(orchestrator.settings, "AI_FALLBACK_PROVIDER", "grok")
    primary_calls = []
    grok_calls = []
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_primary_model",
        lambda payload: primary_calls.append(payload) or _model_result(0.65),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        lambda provider, payload, **kwargs: grok_calls.append((provider, payload)) or _model_result(0.91),
    )

    result = orchestrator.run_assessment_pipeline(
        "I have a sore throat",
        age=22,
        medical_history="asthma",
        language="en",
    )

    assert result["explanation"]["is_fallback"] is True
    assert "medical_history" not in primary_calls[0]
    assert grok_calls[0][0] == "grok"


def test_red_flag_screening_precedes_external_models(monkeypatch):
    monkeypatch.setattr(orchestrator.settings, "AI_MODEL_SERVICE_URL", "http://model")
    monkeypatch.setattr(orchestrator.settings, "AI_LOCAL_SPECIALTY_MODEL", True)
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_local_model",
        lambda text: (_ for _ in ()).throw(AssertionError("Local model called")),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_primary_model",
        lambda payload: (_ for _ in ()).throw(AssertionError("Model called")),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Fallback called")),
    )

    result = orchestrator.run_assessment_pipeline("I have breathing difficulty")

    assert result["is_emergency"] is True
    assert result["urgency"] == "emergency"
    assert result["model_version"] == "deterministic-safety-gate"


def test_local_model_is_used_when_enabled(monkeypatch):
    monkeypatch.setattr(orchestrator.settings, "AI_LOCAL_SPECIALTY_MODEL", True)
    monkeypatch.setattr(orchestrator.settings, "AI_MODEL_SERVICE_URL", "http://model")
    model_inputs = []
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_local_model",
        lambda text: model_inputs.append(text) or _model_result(),
    )
    monkeypatch.setattr(
        orchestrator,
        "analyze_with_primary_model",
        lambda payload: (_ for _ in ()).throw(AssertionError("External model called")),
    )

    result = orchestrator.run_assessment_pipeline("gala kharab")

    assert model_inputs == ["sore_throat"]
    assert result["recommended_specialty"] == "ENT"
    assert result["model_version"] == "test-model"


def test_negated_red_flag_does_not_escalate():
    result = orchestrator.run_assessment_pipeline("I have no chest pain")

    assert result["is_emergency"] is False


def test_fallback_deidentification_removes_common_contact_details():
    text = "My name is Ali, call me at 03001234567 or ali@example.com, my address is Main Road"
    cleaned = _remove_identifiers(text)

    assert "Ali" not in cleaned
    assert "03001234567" not in cleaned
    assert "ali@example.com" not in cleaned
    assert "Main Road" not in cleaned


def test_grok_request_only_contains_redacted_patient_details(monkeypatch):
    monkeypatch.setattr(model_clients.settings, "GROK_API_KEY", "test-key")
    request_payload = {}

    class MockResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{
                    "message": {
                        "content": json.dumps(_model_result())
                    }
                }]
            }

    def mock_post(url, **kwargs):
        request_payload.update(kwargs)
        return MockResponse()

    monkeypatch.setattr(model_clients.requests, "post", mock_post)
    model_clients.analyze_with_grok(
        {
            "text": "Ali has fever; call 03001234567",
            "duration": "2 days",
            "age": 22,
            "medical_history": "Ali has asthma",
            "language": "ur_roman",
        },
        identifiers=("Ali",),
    )
    transmitted = json.loads(request_payload["json"]["messages"][1]["content"])

    assert "Ali" not in transmitted["text"]
    assert "03001234567" not in transmitted["text"]
    assert "medical_history" not in transmitted
    assert transmitted["age"] == 22


def test_gemini_request_uses_configured_model_and_redacts_patient_details(monkeypatch):
    monkeypatch.setattr(model_clients.settings, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        model_clients.settings,
        "GEMINI_API_URL",
        "https://example.test/models/{model}:generateContent",
    )
    monkeypatch.setattr(model_clients.settings, "GEMINI_MODEL", "test-gemini")
    request_data = {}

    class MockResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{"text": json.dumps(_model_result())}]
                    }
                }]
            }

    def mock_post(url, **kwargs):
        request_data.update({"url": url, **kwargs})
        return MockResponse()

    monkeypatch.setattr(model_clients.requests, "post", mock_post)
    model_clients.analyze_with_gemini(
        {
            "text": "Ali has fever; call 03001234567",
            "duration": "2 days",
            "age": 22,
            "medical_history": "Ali has asthma",
            "language": "ur_roman",
        },
        identifiers=("Ali",),
    )
    transmitted = json.loads(
        request_data["json"]["contents"][0]["parts"][0]["text"]
    )

    assert request_data["url"] == "https://example.test/models/test-gemini:generateContent"
    assert request_data["headers"]["x-goog-api-key"] == "test-key"
    assert "Ali" not in transmitted["text"]
    assert "03001234567" not in transmitted["text"]
    assert "Ali" not in transmitted["medical_history"]
    assert transmitted["age"] == 22


def test_fallback_payload_removes_address_before_provider_call():
    safe_payload = _fallback_payload(
        {
            "text": "Fever, my address is 12 Main Road",
            "medical_history": "My address is 12 Main Road",
        }
    )

    assert "12 Main Road" not in safe_payload["text"]
    assert "12 Main Road" not in safe_payload["medical_history"]


def test_model_response_rejects_specialties_outside_the_approved_list():
    invalid_result = _model_result()
    invalid_result["specialty"] = "Internal Medicine"

    try:
        _validate_result(invalid_result, "test model")
    except ValueError:
        pass
    else:
        raise AssertionError("Unsupported specialty should be rejected.")

    assert len(SUPPORTED_SPECIALTIES) == 10
