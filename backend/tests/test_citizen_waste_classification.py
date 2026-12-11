import base64
import io
import json
import numpy as np
import pytest
from PIL import Image, ImageFilter

from app import create_app
from app.api.v1.ai_routes import reset_public_classify_rate_limit
from app.config import Config
from app.ml.waste_classifier import WasteClassifier
from app.repositories.data_store import DataStore
from app.services.ai_service import AIService
from app.services.gemini_vision_service import GeminiVisionService


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    reset_public_classify_rate_limit()
    with app.test_client() as c:
        yield c


def make_textured_image_b64(rgb_base=(80, 140, 200), size=(160, 160), fmt="JPEG") -> str:
    rng = np.random.default_rng(42)
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    for ch in range(3):
        noise = rng.integers(-40, 41, size=(size[1], size[0]))
        arr[:, :, ch] = np.clip(rgb_base[ch] + noise, 0, 255).astype(np.uint8)
    # Add geometric stripes so edge density is realistic and not blurry
    arr[20:140:8, 20:140, :] = np.clip(np.array(rgb_base) + 55, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    mime = "png" if fmt.upper() == "PNG" else "jpeg"
    return f"data:image/{mime};base64," + base64.b64encode(buf.getvalue()).decode("utf-8")


def make_blurry_image_b64(size=(160, 160)) -> str:
    arr = np.full((size[1], size[0], 3), 120, dtype=np.uint8)
    # Soft gradient with very low high-frequency edges -> blurry but non-uniform std > 6
    x = np.linspace(40, 200, size[0], dtype=np.uint8)
    arr[:, :, 0] = x[None, :]
    arr[:, :, 1] = x[None, :]
    arr[:, :, 2] = 100
    img = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(radius=8))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")


# ----------------------------------------------------------------------------
# 1. Trained MobileNetV3-Small Activation & Valid Image Classification
# ----------------------------------------------------------------------------
def test_trained_mobilenetv3_model_is_active():
    clf = AIService.get_classifier()
    assert clf.is_trained_model is True
    assert clf.deployment_mode == "TRAINED_PYTORCH_ARTIFACT"
    assert clf.torch_model is not None

    img_b64 = make_textured_image_b64((90, 140, 80))
    res = AIService.analyze_waste_image(img_b64, report_type="OVERFLOWING_BIN")
    assert res["status"] in ["COMPLETED", "NEEDS_HUMAN_REVIEW"]
    assert res["is_trained_model"] is True
    assert res["deployment_mode"] == "TRAINED_PYTORCH_ARTIFACT"
    assert res["result"]["primary_category"] in WasteClassifier.CLASSES + ["UNKNOWN"]
    assert 0.0 <= res["confidence"] <= 1.0
    assert "segregation_guide" in res["result"]


# ----------------------------------------------------------------------------
# 2-6. Per-Category Classification & Segregation Guidance (5 TrashNet Classes)
# ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "category,expected_bin_kw,expected_disposal_kw",
    [
        ("ORGANIC", "Wet Waste", "Compost"),
        ("PLASTIC", "Dry Recyclable Waste", "Recycling"),
        ("PAPER", "Dry Waste", "Paper"),
        ("METAL", "Dry Recyclable Waste", "Metal"),
        ("GLASS", "Dry Recyclable Waste", "Glass"),
    ],
)
def test_five_core_waste_categories_and_guidance(monkeypatch, category, expected_bin_kw, expected_disposal_kw):
    img_b64 = make_textured_image_b64((110, 120, 130))
    probs = {c: 0.03 for c in ["GLASS", "PAPER", "PLASTIC", "METAL", "ORGANIC"]}
    probs[category] = 0.88
    probs["HAZARDOUS"] = 0.0

    clf = AIService.get_classifier()
    monkeypatch.setattr(
        clf,
        "predict",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": "TRAINED_PYTORCH_ARTIFACT",
            "is_trained_model": True,
            "primary_category": category,
            "confidence": 0.88,
            "inference_duration_ms": 12.5,
            "category_probabilities": probs,
            "quality": {"is_valid": True, "is_acceptable": True, "too_dark": False, "too_bright": False, "blurry": False, "is_uniform_or_blank": False, "quality_issues": []},
            "is_multi_material": False,
            "prob_margin": 0.85,
            "top_candidates": [{"category": category, "probability": 0.88}],
            "needs_secondary_analysis": False,
            "rejection_reason": None,
            "error_message": None,
        },
    )

    # Ensure Gemini is NOT unnecessarily called for high-confidence single-material predictions
    gemini_called = {"count": 0}
    monkeypatch.setattr(
        GeminiVisionService,
        "classify_waste",
        lambda *a, **kw: gemini_called.__setitem__("count", gemini_called["count"] + 1),
    )

    analysis = AIService.analyze_waste_image(img_b64)
    assert gemini_called["count"] == 0
    assert analysis["status"] == "COMPLETED"
    assert analysis["inference_source"] == "LOCAL_MOBILENETV3"
    assert analysis["result"]["primary_category"] == category
    guide = analysis["result"]["segregation_guide"]
    assert expected_bin_kw in guide["recommended_bin"]
    assert expected_disposal_kw in guide["disposal_method"]


# ----------------------------------------------------------------------------
# 7-9 & 13. Low-Confidence, Mixed, Hazardous, and Gemini Failure Handling
# ----------------------------------------------------------------------------
def test_low_confidence_triggers_gemini_fallback_success(monkeypatch):
    img_b64 = make_textured_image_b64((130, 130, 120))
    clf = AIService.get_classifier()
    monkeypatch.setattr(
        clf,
        "predict",
        lambda *_args, **_kwargs: {
            "status": "NEEDS_HUMAN_REVIEW",
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": "TRAINED_PYTORCH_ARTIFACT",
            "is_trained_model": True,
            "primary_category": "PLASTIC",
            "confidence": 0.39,
            "inference_duration_ms": 10.0,
            "category_probabilities": {"PLASTIC": 0.39, "GLASS": 0.30, "PAPER": 0.15, "METAL": 0.10, "ORGANIC": 0.06, "HAZARDOUS": 0.0},
            "quality": {"is_valid": True, "is_acceptable": True, "too_dark": False, "too_bright": False, "blurry": False, "is_uniform_or_blank": False, "quality_issues": []},
            "is_multi_material": True,
            "prob_margin": 0.09,
            "top_candidates": [],
            "needs_secondary_analysis": True,
            "rejection_reason": "Low confidence",
            "error_message": None,
        },
    )

    monkeypatch.setattr(
        GeminiVisionService,
        "classify_waste",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "available": True,
            "model_name": "gemini-2.0-flash",
            "category": "PLASTIC",
            "confidence": 0.84,
            "is_mixed_waste": False,
            "possible_hazardous": False,
            "detected_items": ["PET water bottle", "plastic wrapper"],
            "explanation": "Clear PET plastic bottles and packaging visible.",
            "safety_warnings": [],
            "recommended_human_review": False,
            "error_message": None,
        },
    )

    analysis = AIService.analyze_waste_image(img_b64)
    assert analysis["inference_source"] == "HYBRID_LOCAL_AND_GEMINI"
    assert analysis["result"]["gemini_fallback"]["used"] is True
    assert analysis["result"]["primary_category"] == "PLASTIC"
    assert analysis["confidence"] == 0.84
    assert analysis["status"] == "COMPLETED"


def test_mixed_and_hazardous_waste_flagged_for_human_review(monkeypatch):
    img_b64 = make_textured_image_b64((150, 60, 50))
    clf = AIService.get_classifier()
    monkeypatch.setattr(
        clf,
        "predict",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": "TRAINED_PYTORCH_ARTIFACT",
            "is_trained_model": True,
            "primary_category": "METAL",
            "confidence": 0.62,
            "inference_duration_ms": 11.0,
            "category_probabilities": {"METAL": 0.62, "PLASTIC": 0.25, "GLASS": 0.08, "PAPER": 0.03, "ORGANIC": 0.02, "HAZARDOUS": 0.0},
            "quality": {"is_valid": True, "is_acceptable": True, "too_dark": False, "too_bright": False, "blurry": False, "is_uniform_or_blank": False, "quality_issues": []},
            "is_multi_material": True,
            "prob_margin": 0.37,
            "top_candidates": [],
            "needs_secondary_analysis": True,
            "rejection_reason": None,
            "error_message": None,
        },
    )

    # Case A: Mixed waste via Gemini
    monkeypatch.setattr(
        GeminiVisionService,
        "classify_waste",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "available": True,
            "model_name": "gemini-2.0-flash",
            "category": "UNKNOWN",
            "confidence": 0.55,
            "is_mixed_waste": True,
            "possible_hazardous": False,
            "detected_items": ["food wrappers", "soda cans", "wet leftovers"],
            "explanation": "Mixed municipal litter containing plastics, cans, and wet waste.",
            "safety_warnings": ["Separate dry recyclables if safe."],
            "recommended_human_review": True,
            "error_message": None,
        },
    )
    mixed_res = AIService.analyze_waste_image(img_b64, report_type="SCATTERED_WASTE")
    assert mixed_res["status"] == "NEEDS_HUMAN_REVIEW"
    assert mixed_res["result"]["primary_category"] == "UNKNOWN"
    assert mixed_res["result"]["is_multi_material"] is True

    # Case B: Possible hazardous waste via Gemini
    monkeypatch.setattr(
        GeminiVisionService,
        "classify_waste",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "available": True,
            "model_name": "gemini-2.0-flash",
            "category": "HAZARDOUS",
            "confidence": 0.78,
            "is_mixed_waste": False,
            "possible_hazardous": True,
            "detected_items": ["leaking car battery", "chemical container"],
            "explanation": "Appears to contain damaged batteries and chemical containers.",
            "safety_warnings": ["Keep clear; potential corrosive acid hazard."],
            "recommended_human_review": True,
            "error_message": None,
        },
    )
    haz_res = AIService.analyze_waste_image(img_b64, report_type="HAZARDOUS_WASTE", description="Old leaking battery")
    assert haz_res["status"] == "NEEDS_HUMAN_REVIEW"
    assert haz_res["result"]["primary_category"] == "HAZARDOUS"
    assert haz_res["result"]["needs_human_review"] is True
    assert len(haz_res["result"]["safety_warnings"]) >= 1
    assert "Hazardous" in haz_res["result"]["segregation_guide"]["recommended_bin"]


def test_gemini_api_failure_falls_back_to_human_review(monkeypatch):
    img_b64 = make_textured_image_b64((100, 100, 100))
    clf = AIService.get_classifier()
    monkeypatch.setattr(
        clf,
        "predict",
        lambda *_args, **_kwargs: {
            "status": "NEEDS_HUMAN_REVIEW",
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": "TRAINED_PYTORCH_ARTIFACT",
            "is_trained_model": True,
            "primary_category": "PLASTIC",
            "confidence": 0.42,
            "inference_duration_ms": 9.0,
            "category_probabilities": {"PLASTIC": 0.42, "PAPER": 0.31, "GLASS": 0.15, "METAL": 0.08, "ORGANIC": 0.04, "HAZARDOUS": 0.0},
            "quality": {"is_valid": True, "is_acceptable": True, "too_dark": False, "too_bright": False, "blurry": False, "is_uniform_or_blank": False, "quality_issues": []},
            "is_multi_material": True,
            "prob_margin": 0.11,
            "top_candidates": [],
            "needs_secondary_analysis": True,
            "rejection_reason": "Low confidence",
            "error_message": None,
        },
    )

    # Simulate Gemini timeout / network exception inside GeminiVisionService
    monkeypatch.setenv("GEMINI_API_KEY", "test-dummy-key-12345")
    import google.generativeai as genai

    def raise_timeout(*_args, **_kwargs):
        raise TimeoutError("Simulated Gemini API timeout")

    monkeypatch.setattr(genai, "configure", lambda **_kw: None)
    monkeypatch.setattr(genai, "GenerativeModel", lambda **_kw: type("M", (), {"generate_content": raise_timeout})())

    analysis = AIService.analyze_waste_image(img_b64, report_type="HAZARDOUS_WASTE", description="leaking battery")
    assert analysis["status"] == "NEEDS_HUMAN_REVIEW"
    assert analysis["result"]["gemini_fallback"]["status"] == "FAILED"
    assert analysis["result"]["needs_human_review"] is True
    assert analysis["result"]["primary_category"] == "HAZARDOUS"


# ----------------------------------------------------------------------------
# 10-12 & 14. Public Citizen Classify API (Blurry, Invalid, Oversized, Rate Limit)
# ----------------------------------------------------------------------------
def test_public_classify_endpoint_anonymous_and_quality_checks(client):
    # Anonymous valid request (no Authorization header)
    img_b64 = make_textured_image_b64((70, 150, 90))
    res = client.post("/api/v1/public/classify-image", json={"image": img_b64, "report_type": "OVERFLOWING_BIN"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["is_trained_model"] is True
    assert "result" in body
    assert "segregation_guide" in body["result"]
    assert "category_probabilities" in body["result"]

    # Blurry image detection
    blurry_b64 = make_blurry_image_b64()
    blur_res = client.post("/api/v1/public/classify-image", json={"image": blurry_b64})
    assert blur_res.status_code == 200
    blur_body = blur_res.get_json()
    assert blur_body["status"] == "NEEDS_HUMAN_REVIEW"
    assert blur_body["result"]["quality"]["blurry"] is True
    assert blur_body["result"]["quality"]["is_acceptable"] is False
    assert len(blur_body["result"]["quality"]["quality_issues"]) >= 1


def test_public_classify_rejects_invalid_and_oversized_images(client, monkeypatch):
    # Invalid MIME data URI
    bad_mime = "data:text/plain;base64," + base64.b64encode(b"not an image").decode("utf-8")
    res_mime = client.post("/api/v1/public/classify-image", json={"image": bad_mime})
    assert res_mime.status_code == 400
    assert res_mime.get_json()["error"] in ["INVALID_IMAGE_FORMAT", "INVALID_IMAGE"]

    # Corrupted image bytes
    corrupt_b64 = "data:image/jpeg;base64," + base64.b64encode(b"corrupted-jpeg-bytes").decode("utf-8")
    res_corrupt = client.post("/api/v1/public/classify-image", json={"image": corrupt_b64})
    assert res_corrupt.status_code == 400

    # Oversized payload (> max bytes)
    monkeypatch.setattr(Config, "MAX_CLASSIFY_IMAGE_BYTES", 1024)
    big_b64 = make_textured_image_b64((90, 90, 90), size=(300, 300))
    res_big = client.post("/api/v1/public/classify-image", json={"image": big_b64})
    assert res_big.status_code == 413
    assert res_big.get_json()["error"] == "PAYLOAD_TOO_LARGE"


def test_public_classify_rate_limit(client, monkeypatch):
    monkeypatch.setattr(Config, "PUBLIC_CLASSIFY_RATE_LIMIT_PER_MIN", 2)
    reset_public_classify_rate_limit()
    img_b64 = make_textured_image_b64((60, 120, 80))

    assert client.post("/api/v1/public/classify-image", json={"image": img_b64}).status_code == 200
    assert client.post("/api/v1/public/classify-image", json={"image": img_b64}).status_code == 200
    res_limited = client.post("/api/v1/public/classify-image", json={"image": img_b64})
    assert res_limited.status_code == 429
    assert res_limited.get_json()["error"] == "RATE_LIMIT_EXCEEDED"


# ----------------------------------------------------------------------------
# 15-18. Citizen Correction, Report Submission, DB Persistence & Tracking View
# ----------------------------------------------------------------------------
def test_citizen_correction_persistence_and_tracking_flow(client, monkeypatch):
    img_b64 = make_textured_image_b64((120, 140, 160))
    clf = AIService.get_classifier()

    # Force predictable local AI classification as PAPER
    monkeypatch.setattr(
        clf,
        "predict",
        lambda *_args, **_kwargs: {
            "status": "COMPLETED",
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": "TRAINED_PYTORCH_ARTIFACT",
            "is_trained_model": True,
            "primary_category": "PAPER",
            "confidence": 0.82,
            "inference_duration_ms": 14.0,
            "category_probabilities": {"PAPER": 0.82, "PLASTIC": 0.08, "GLASS": 0.04, "METAL": 0.04, "ORGANIC": 0.02, "HAZARDOUS": 0.0},
            "quality": {"is_valid": True, "is_acceptable": True, "too_dark": False, "too_bright": False, "blurry": False, "is_uniform_or_blank": False, "quality_issues": []},
            "is_multi_material": False,
            "prob_margin": 0.74,
            "top_candidates": [],
            "needs_secondary_analysis": False,
            "rejection_reason": None,
            "error_message": None,
        },
    )

    # Citizen corrects AI prediction from PAPER to PLASTIC
    sub_res = client.post("/api/v1/public/reports", json={
        "report_type": "SCATTERED_WASTE",
        "latitude": 19.0765,
        "longitude": 72.9985,
        "address_text": "Sector 9 Market Road",
        "description": "Plastic bottles mixed near paper cartons.",
        "image": img_b64,
        "citizen_corrected_category": "PLASTIC",
    })
    assert sub_res.status_code == 201
    sub_data = sub_res.get_json()
    token = sub_data["tracking_token"]
    report_number = sub_data["report_number"]

    assert sub_data["citizen_corrected_category"] == "PLASTIC"
    assert sub_data["effective_waste_category"] == "PLASTIC"
    # Original AI prediction MUST NOT be overwritten
    assert sub_data["ai_analysis"]["result"]["primary_category"] == "PAPER"
    assert sub_data["ai_analysis"]["result"]["citizen_corrected"] is True
    assert sub_data["ai_analysis"]["result"]["citizen_corrected_category"] == "PLASTIC"

    # Verify DataStore persistence
    store = DataStore.get_instance()
    saved_reports = store.list("waste_reports", lambda r: r.get("report_number") == report_number)
    assert len(saved_reports) == 1
    rep = saved_reports[0]
    assert rep["ai_predicted_category"] == "PAPER"
    assert rep["citizen_corrected_category"] == "PLASTIC"
    assert rep["effective_waste_category"] == "PLASTIC"

    saved_ai = store.list("ai_analyses", lambda a: a.get("report_id") == rep["id"])
    assert len(saved_ai) == 1
    assert saved_ai[0]["citizen_corrected"] is True
    assert saved_ai[0]["citizen_corrected_category"] == "PLASTIC"
    assert saved_ai[0]["result"]["primary_category"] == "PAPER"

    # Verify Tracking Endpoint exposes saved AI summary & segregation info
    track_res = client.get(f"/api/v1/public/track/{token}")
    assert track_res.status_code == 200
    track_data = track_res.get_json()
    assert track_data["citizen_corrected_category"] == "PLASTIC"
    assert track_data["effective_waste_category"] == "PLASTIC"
    ai_summary = track_data["ai_summary"]
    assert ai_summary is not None
    assert ai_summary["primary_category"] == "PAPER"
    assert ai_summary["citizen_corrected"] is True
    assert ai_summary["citizen_corrected_category"] == "PLASTIC"
    assert ai_summary["effective_category"] == "PLASTIC"
    assert "segregation_guide" in ai_summary
    assert "Plastic" in ai_summary["segregation_guide"]["display_name"]
