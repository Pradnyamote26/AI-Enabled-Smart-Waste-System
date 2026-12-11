import importlib.util
import io
import json
import logging
import os
import re
from PIL import Image

from app.config import Config
from app.ml.segregation_guide import CANONICAL_CATEGORIES, normalize_waste_category

logger = logging.getLogger(__name__)


def _get_genai_sdk():
    """Import google.generativeai lazily so gRPC/protobuf are not loaded at boot."""
    try:
        import google.generativeai as genai
        return genai
    except ImportError:
        return None


class GeminiVisionService:
    """
    Optional Secondary Vision AI Service using Google Gemini API.
    Triggered ONLY when the local MobileNetV3 model has low confidence,
    detects multi-material ambiguity, or hazardous waste is suspected.
    """

    DEFAULT_TIMEOUT_SECONDS = 25.0

    @classmethod
    def _get_api_key(cls) -> str:
        key = (os.environ.get("GEMINI_API_KEY") or Config.GEMINI_API_KEY or "").strip()
        if not key or key.lower().startswith("your-") or key == "changeme":
            return ""
        return key

    @classmethod
    def _get_model_name(cls) -> str:
        return (os.environ.get("GEMINI_VISION_MODEL") or Config.GEMINI_VISION_MODEL or "gemini-3.5-flash-lite").strip()

    @classmethod
    def is_configured(cls) -> bool:
        return bool(importlib.util.find_spec("google.generativeai") is not None and cls._get_api_key())

    @classmethod
    def _prepare_image(cls, image_data) -> Image.Image:
        from app.ml.waste_classifier import WasteClassifier

        img = WasteClassifier.load_image(image_data)
        img_copy = img.copy()
        img_copy.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img_copy.save(buf, format="JPEG", quality=85)
        buf.seek(0)
        return Image.open(buf)

    @classmethod
    def _extract_json(cls, raw_text: str) -> dict:
        text = (raw_text or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("Gemini response did not contain a valid JSON object.")
        return json.loads(match.group(0))

    @classmethod
    def classify_waste(
        cls,
        image_data,
        local_prediction: dict | None = None,
        report_type: str = "",
        description: str = "",
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> dict:
        """
        Performs secondary waste classification with Google Gemini Vision.
        Never exposes API keys. Returns structured dict with status:
        - COMPLETED: valid parsed classification
        - UNAVAILABLE: API key or SDK not configured
        - FAILED: API/network/timeout/parse failure (caller should recommend human review)
        """
        api_key = cls._get_api_key()
        genai = _get_genai_sdk()
        if genai is None:
            return {
                "status": "UNAVAILABLE",
                "available": False,
                "error_message": "google-generativeai package is not installed.",
                "recommended_human_review": True,
            }

        if not api_key:
            return {
                "status": "UNAVAILABLE",
                "available": False,
                "error_message": "GEMINI_API_KEY is not configured.",
                "recommended_human_review": True,
            }

        model_name = cls._get_model_name()

        try:
            pil_img = cls._prepare_image(image_data)
            local_cat = (local_prediction or {}).get("primary_category", "UNKNOWN")
            local_conf = (local_prediction or {}).get("confidence", 0.0)

            prompt = (
                "You are an expert municipal waste-segregation computer vision assistant.\n"
                "Analyze this citizen-uploaded waste photo and classify the primary waste material into EXACTLY ONE of:\n"
                "ORGANIC, PLASTIC, PAPER, METAL, GLASS, HAZARDOUS, UNKNOWN\n\n"
                "Rules:\n"
                "- Use UNKNOWN if multiple waste streams are heavily mixed or if the waste is unclear/unidentifiable.\n"
                "- Use HAZARDOUS only if batteries, chemicals, paint tins, syringes/medical waste, e-waste, or toxic items appear.\n"
                "- Never claim certainty on hazardous waste; always set recommended_human_review=true when hazardous or mixed.\n"
                f"Context from local MobileNetV3 model: category={local_cat}, confidence={local_conf:.2f}. "
                f"Citizen report_type='{report_type}', description='{description[:200]}'.\n\n"
                "Return ONLY valid JSON with these exact keys:\n"
                "{\n"
                '  "category": "ORGANIC|PLASTIC|PAPER|METAL|GLASS|HAZARDOUS|UNKNOWN",\n'
                '  "confidence": 0.0,\n'
                '  "category_probabilities": {\n'
                '    "ORGANIC": 0.0, "PLASTIC": 0.0, "PAPER": 0.0, "METAL": 0.0,\n'
                '    "GLASS": 0.0, "HAZARDOUS": 0.0, "UNKNOWN": 0.0\n'
                '  },\n'
                '  "is_mixed_waste": false,\n'
                '  "possible_hazardous": false,\n'
                '  "is_container_bin": false,\n'
                '  "detected_items": ["item1"],\n'
                '  "explanation": "1-2 concise sentences explaining what is visible and why.",\n'
                '  "safety_warnings": ["optional warning"],\n'
                '  "recommended_human_review": false\n'
                "}"
            )

            genai.configure(api_key=api_key)
            candidate_models = []
            for m in [model_name, "gemini-3.5-flash-lite", "gemini-flash-latest"]:
                if m and m not in candidate_models:
                    candidate_models.append(m)

            response = None
            used_model = model_name
            last_exc = None
            for cand in candidate_models:
                try:
                    model = genai.GenerativeModel(model_name=cand)
                    response = model.generate_content(
                        [prompt, pil_img],
                        request_options={"timeout": timeout_seconds},
                        generation_config={
                            "temperature": 0.1,
                            "response_mime_type": "application/json",
                        },
                    )
                    used_model = cand
                    break
                except Exception as inner_exc:
                    last_exc = inner_exc
                    if "NotFound" in type(inner_exc).__name__ or "404" in str(inner_exc):
                        logger.warning("Gemini model %s unavailable (%s); trying fallback model.", cand, type(inner_exc).__name__)
                        continue
                    raise

            if response is None and last_exc is not None:
                raise last_exc

            raw_text = getattr(response, "text", None) or ""
            parsed = cls._extract_json(raw_text)

            category = normalize_waste_category(parsed.get("category"))
            if category not in CANONICAL_CATEGORIES:
                category = "UNKNOWN"

            try:
                confidence = float(parsed.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            confidence = round(max(0.0, min(1.0, confidence)), 3)

            is_mixed = bool(parsed.get("is_mixed_waste", False))
            possible_hazardous = bool(parsed.get("possible_hazardous", category == "HAZARDOUS"))
            if category == "HAZARDOUS":
                possible_hazardous = True

            detected_items = parsed.get("detected_items") or []
            if not isinstance(detected_items, list):
                detected_items = [str(detected_items)]
            detected_items = [str(x)[:60] for x in detected_items[:5]]

            safety_warnings = parsed.get("safety_warnings") or []
            if not isinstance(safety_warnings, list):
                safety_warnings = [str(safety_warnings)]
            safety_warnings = [str(w)[:200] for w in safety_warnings if str(w).strip()]

            recommended_human_review = bool(parsed.get("recommended_human_review", False))
            if possible_hazardous or category in ("HAZARDOUS", "UNKNOWN") or confidence < 0.60:
                recommended_human_review = True

            if possible_hazardous:
                # Never pretend visual AI can verify chemical/hazardous composition reliably
                confidence = min(confidence, 0.80)
                if not safety_warnings:
                    safety_warnings.append(
                        "Possible hazardous waste detected visually; requires human supervisor verification and special handling."
                    )

            explanation = str(parsed.get("explanation") or "").strip()
            if not explanation:
                explanation = f"Secondary Gemini Vision analysis identified {category.lower()} waste."

            # Build normalized 7-class category_probabilities aligned with Gemini's assessment
            raw_probs = parsed.get("category_probabilities")
            norm_probs = {c: 0.0 for c in CANONICAL_CATEGORIES}
            if isinstance(raw_probs, dict) and raw_probs:
                for k, v in raw_probs.items():
                    canon_k = normalize_waste_category(k)
                    try:
                        norm_probs[canon_k] = max(norm_probs[canon_k], max(0.0, float(v)))
                    except (TypeError, ValueError):
                        pass
            total_p = sum(norm_probs.values())
            if total_p <= 0.0:
                norm_probs[category] = confidence
                rem = max(0.0, 1.0 - confidence)
                if is_mixed and category != "UNKNOWN":
                    norm_probs["UNKNOWN"] = round(rem * 0.6, 3)
                    other_rem = rem - norm_probs["UNKNOWN"]
                else:
                    other_rem = rem
                others = [c for c in CANONICAL_CATEGORIES if c != category and norm_probs[c] == 0.0]
                if others and other_rem > 0:
                    share = other_rem / len(others)
                    for oc in others:
                        norm_probs[oc] = share
                total_p = sum(norm_probs.values())

            if total_p > 0:
                norm_probs = {k: round(v / total_p, 3) for k, v in norm_probs.items()}

            return {
                "status": "COMPLETED",
                "available": True,
                "model_name": used_model,
                "category": category,
                "confidence": confidence,
                "category_probabilities": norm_probs,
                "is_mixed_waste": is_mixed,
                "possible_hazardous": possible_hazardous,
                "is_container_bin": parsed.get("is_container_bin"),
                "detected_items": detected_items,
                "explanation": explanation,
                "safety_warnings": safety_warnings,
                "recommended_human_review": recommended_human_review,
                "error_message": None,
            }

        except Exception as exc:
            logger.warning("Gemini Vision fallback failed (%s): %s", model_name, type(exc).__name__)
            return {
                "status": "FAILED",
                "available": True,
                "model_name": model_name,
                "error_message": f"Secondary Vision AI unavailable ({type(exc).__name__}). Routed for human review.",
                "recommended_human_review": True,
            }
