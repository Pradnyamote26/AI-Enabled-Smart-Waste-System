from datetime import datetime, timezone

from app.config import Config
from app.ml.waste_classifier import WasteClassifier
from app.ml.proof_comparator import ProofComparator
from app.ml.triage_engine import TriageEngine
from app.ml.hotspot_forecaster import HotspotForecaster
from app.ml.segregation_guide import get_segregation_guidance, normalize_waste_category
from app.services.gemini_vision_service import GeminiVisionService

HAZARDOUS_KEYWORDS = (
    "hazard",
    "battery",
    "batteries",
    "chemical",
    "medical",
    "syringe",
    "needle",
    "biohazard",
    "paint",
    "acid",
    "toxic",
    "e-waste",
    "ewaste",
    "pesticide",
    "oil",
    "solvent",
)


class AIService:
    """
    Unified Hybrid AI & Computer Vision Service for EcoRoute.
    Integrates:
    - WasteClassifier (MobileNetV3-Small local primary model + quality guardrails + fill estimation)
    - GeminiVisionService (Optional secondary Vision AI for low confidence, mixed, or hazardous scenes)
    - SegregationGuide (Structured municipal disposal & safety guidance)
    - ProofComparator (Before/After SSIM and clutter entropy verification)
    - TriageEngine (Multi-factor transparent priority scoring, duplicate detection)
    - HotspotForecaster (Spatial cluster analysis and honest demand forecasting)
    """

    MODEL_NAME = WasteClassifier.MODEL_NAME
    MODEL_VERSION = WasteClassifier.MODEL_VERSION

    _classifier = None

    @classmethod
    def get_classifier(cls):
        if cls._classifier is None:
            cls._classifier = WasteClassifier()
        return cls._classifier

    @classmethod
    def _has_hazardous_signal(cls, report_type: str, description: str) -> bool:
        combined = f"{report_type or ''} {description or ''}".lower()
        return any(kw in combined for kw in HAZARDOUS_KEYWORDS)

    @classmethod
    def analyze_waste_image(
        cls,
        image_bytes_or_base64,
        report_type="OVERFLOWING_BIN",
        description="",
        max_bytes: int | None = None,
    ):
        """
        Hybrid Computer Vision pipeline on submitted waste photo:
        1. Validates & decodes image, runs quality checks (dark/bright/blurry/blank).
        2. Runs local MobileNetV3-Small primary classification.
        3. Triggers Google Gemini Vision fallback ONLY when:
           - local confidence < threshold, OR
           - multiple waste materials are detected, OR
           - hazardous waste is suspected, OR
           - local model is running in fallback/uncertain state.
        4. Attaches municipal segregation instructions & safety warnings.
        5. Evaluates container fill/overflow and computes triage priority.
        """
        clf = cls.get_classifier()

        # 1. Local Primary Classification
        pred = clf.predict(image_bytes_or_base64, max_bytes=max_bytes)
        if pred.get("status") == "FAILED":
            return {
                "status": "FAILED",
                "error_message": pred.get("error_message"),
                "model_name": clf.MODEL_NAME,
                "model_version": clf.MODEL_VERSION,
                "deployment_mode": clf.deployment_mode,
                "is_trained_model": pred.get("is_trained_model", False),
                "confidence": 0.0,
                "result": None,
            }

        quality = pred.get("quality", {})
        unreadable_quality = (
            quality.get("too_dark")
            or quality.get("too_bright")
            or quality.get("is_uniform_or_blank")
        )

        local_category = pred.get("primary_category", "UNKNOWN")
        local_confidence = float(pred.get("confidence", 0.0))
        is_complex_scene = bool(pred.get("is_complex_scene", False))
        is_multi_material = bool(pred.get("is_multi_material", False))
        hazardous_suspected = cls._has_hazardous_signal(report_type, description)

        # Decide whether secondary Gemini Vision should be invoked
        low_confidence = local_confidence < Config.AI_CONFIDENCE_THRESHOLD
        should_use_gemini = (
            not unreadable_quality
            and (
                low_confidence
                or is_multi_material
                or is_complex_scene
                or hazardous_suspected
                or local_category == "UNKNOWN"
                or not pred.get("is_trained_model", False)
            )
        )

        final_category = local_category
        final_confidence = local_confidence
        is_mixed = is_multi_material
        extra_warnings = []
        explanation = ""
        inference_source = (
            "LOCAL_MOBILENETV3" if pred.get("is_trained_model") else "HEURISTIC_FALLBACK"
        )
        human_review_reason = pred.get("rejection_reason")
        status = pred.get("status", "COMPLETED")

        gemini_meta = {
            "triggered": False,
            "used": False,
            "status": "NOT_NEEDED",
            "trigger_reason": None,
            "model_name": None,
            "detected_items": [],
            "error_message": None,
        }

        if should_use_gemini:
            reasons = []
            if low_confidence:
                reasons.append(f"local confidence {round(local_confidence * 100)}% < {round(Config.AI_CONFIDENCE_THRESHOLD * 100)}%")
            if is_complex_scene:
                reasons.append("complex outdoor/cluttered waste scene outside single-item TrashNet domain")
            elif is_multi_material:
                reasons.append("multiple material signals detected")
            if hazardous_suspected:
                reasons.append("potential hazardous waste keywords/report type")
            if not pred.get("is_trained_model"):
                reasons.append("local trained weights inactive")

            gemini_meta["triggered"] = True
            gemini_meta["trigger_reason"] = "; ".join(reasons)

            gem_res = GeminiVisionService.classify_waste(
                image_bytes_or_base64,
                local_prediction=pred,
                report_type=report_type,
                description=description,
            )
            gemini_meta["status"] = gem_res.get("status", "FAILED")
            gemini_meta["model_name"] = gem_res.get("model_name")
            gemini_meta["error_message"] = gem_res.get("error_message")

            if gem_res.get("status") == "COMPLETED":
                gemini_meta["used"] = True
                gemini_meta["detected_items"] = gem_res.get("detected_items", [])
                gemini_meta["is_container_bin"] = gem_res.get("is_container_bin")
                gem_cat = normalize_waste_category(gem_res.get("category"))
                gem_conf = float(gem_res.get("confidence", 0.5))
                gemini_meta["category_probabilities"] = gem_res.get("category_probabilities")

                final_category = gem_cat
                final_confidence = gem_conf
                is_mixed = bool(gem_res.get("is_mixed_waste", is_multi_material)) or gem_cat == "UNKNOWN"
                explanation = gem_res.get("explanation") or ""
                extra_warnings.extend(gem_res.get("safety_warnings") or [])
                inference_source = (
                    "HYBRID_LOCAL_AND_GEMINI"
                    if pred.get("is_trained_model")
                    else "GEMINI_VISION_SECONDARY"
                )

                if gem_res.get("recommended_human_review") or gem_cat in ("HAZARDOUS", "UNKNOWN"):
                    status = "NEEDS_HUMAN_REVIEW"
                    human_review_reason = (
                        "Hazardous material suspected — manual supervisor verification required."
                        if gem_cat == "HAZARDOUS" or gem_res.get("possible_hazardous")
                        else "Mixed or uncertain waste detected — manual supervisor verification recommended."
                    )
                elif not quality.get("blurry") and final_confidence >= Config.AI_CONFIDENCE_THRESHOLD:
                    status = "COMPLETED"
                    human_review_reason = None
            else:
                # Gemini unavailable or failed -> fall back honestly to human review recommendation
                inference_source = (
                    "LOCAL_WITH_HUMAN_REVIEW_FALLBACK"
                    if pred.get("is_trained_model")
                    else "HEURISTIC_FALLBACK"
                )
                status = "NEEDS_HUMAN_REVIEW"
                if hazardous_suspected:
                    final_category = "HAZARDOUS"
                    final_confidence = min(local_confidence, 0.45)
                    human_review_reason = (
                        "Potential hazardous waste flagged and secondary AI unavailable; routed to supervisor review."
                    )
                    extra_warnings.append(
                        "Local TrashNet model is not trained on hazardous waste. Supervisor verification is mandatory."
                    )
                else:
                    if is_complex_scene or (is_multi_material and final_confidence < 0.50):
                        final_category = "UNKNOWN"
                        final_confidence = min(local_confidence, 0.45)
                    human_review_reason = (
                        human_review_reason
                        or gem_res.get("error_message")
                        or "Uncertain classification; manual supervisor review recommended."
                    )
                    if gem_res.get("status") == "FAILED":
                        extra_warnings.append(
                            "Secondary Vision AI temporarily unavailable; flagged for human verification."
                        )

        if unreadable_quality:
            final_category = "UNKNOWN"
            status = "NEEDS_HUMAN_REVIEW"
            explanation = pred.get("rejection_reason") or "Image quality is insufficient for reliable waste classification."
        elif not explanation:
            if final_category == "UNKNOWN":
                explanation = (
                    "Waste materials appear mixed or unclear in frame. Manual verification is recommended."
                )
            else:
                explanation = (
                    f"MobileNetV3-Small identified {final_category.lower()} waste "
                    f"with {round(final_confidence * 100)}% confidence."
                )

        # Always keep HAZARDOUS & UNKNOWN flagged for human review
        if final_category in ("HAZARDOUS", "UNKNOWN") or quality.get("blurry"):
            status = "NEEDS_HUMAN_REVIEW"
            if final_category == "HAZARDOUS" and not human_review_reason:
                human_review_reason = "Hazardous waste cannot be reliably confirmed by automated vision alone; human review required."

        # 2. Build Segregation Guidance
        segregation_guide = get_segregation_guidance(
            final_category,
            is_mixed=is_mixed,
            extra_warnings=extra_warnings,
        )

        # 3. Container Fill & Overflow Analysis
        if gemini_meta.get("used") and gemini_meta.get("is_container_bin") is False:
            fill_res = {
                "fill_level_percentage": None,
                "fill_state": "NOT_APPLICABLE",
                "is_overflowing": False,
                "confidence": 0.85,
                "notes": "Open street or ground waste pile detected (not a containerized dustbin); container fill percentage is not applicable.",
            }
        else:
            fill_res = clf.evaluate_fill_and_overflow(image_bytes_or_base64, report_type=report_type)

        # 4. Smart Triage & Prioritization
        is_overflowing = fill_res.get("is_overflowing", False)
        fill_pct = fill_res.get("fill_level_percentage")
        triage_res = TriageEngine.calculate_priority_score(
            report_type=report_type,
            ai_category=final_category,
            is_overflowing=is_overflowing,
            fill_percentage=fill_pct,
            hours_elapsed=0.0,
        )

        if fill_res.get("fill_state") == "UNCERTAIN" or final_category == "UNKNOWN":
            status = "NEEDS_HUMAN_REVIEW"

        # Build honest category_probabilities aligned with the active final assessment
        probabilities_unavailable_reason = None
        if gemini_meta.get("used"):
            gem_probs = gemini_meta.get("category_probabilities")
            if isinstance(gem_probs, dict) and gem_probs:
                probs = {k: round(float(v), 3) for k, v in gem_probs.items()}
            else:
                probs = {c: 0.0 for c in ["ORGANIC", "PLASTIC", "PAPER", "METAL", "GLASS", "HAZARDOUS", "UNKNOWN"]}
                probs[final_category] = round(final_confidence, 3)
                rem = max(0.0, round(1.0 - final_confidence, 3))
                if final_category != "UNKNOWN":
                    probs["UNKNOWN"] = rem
        elif unreadable_quality or is_complex_scene or final_category == "UNKNOWN" or (hazardous_suspected and local_category != "HAZARDOUS"):
            # Do not display contradictory single-item MobileNetV3 probabilities (e.g. PAPER 99%)
            # when the final assessment rejected or overrode them as Unknown/Mixed/Hazardous.
            probs = {}
            probabilities_unavailable_reason = (
                "Single-item probability breakdown withheld because this image is a mixed/complex outdoor scene, unreadable, or requires manual review."
            )
        else:
            probs = dict(pred.get("category_probabilities", {}))
            for cat in ["ORGANIC", "PLASTIC", "PAPER", "METAL", "GLASS", "HAZARDOUS"]:
                probs.setdefault(cat, 0.0)

        result_payload = {
            "quality": quality,
            "primary_category": final_category,
            "primary_material": final_category,  # Backward compatibility with AdminPortal
            "display_category": segregation_guide["display_name"],
            "category_probabilities": probs,
            "probabilities_unavailable_reason": probabilities_unavailable_reason,
            "top_candidates": pred.get("top_candidates", []),
            "is_multi_material": is_mixed,
            "local_prediction": {
                "category": local_category,
                "confidence": local_confidence,
                "model_version": pred.get("model_version"),
                "deployment_mode": clf.deployment_mode,
                "is_trained_model": pred.get("is_trained_model", False),
            },
            "inference_source": inference_source,
            "gemini_fallback": gemini_meta,
            "explanation": explanation,
            "segregation_guide": segregation_guide,
            "safety_warnings": segregation_guide["safety_warnings"],
            "needs_human_review": status == "NEEDS_HUMAN_REVIEW",
            "human_review_reason": human_review_reason,
            "fill_level_percentage": fill_pct,
            "fill_state": fill_res.get("fill_state"),
            "is_overflowing": is_overflowing,
            "recommended_priority": triage_res.get("recommended_priority"),
            "priority_score": triage_res.get("priority_score"),
            "triage_queue": triage_res.get("triage_queue"),
            "scoring_factors": triage_res.get("scoring_factors"),
            "analysis_notes": f"{explanation} {fill_res.get('notes', '')}".strip(),
        }

        return {
            "status": status,
            "model_name": clf.MODEL_NAME,
            "model_version": clf.MODEL_VERSION,
            "deployment_mode": clf.deployment_mode,
            "is_trained_model": pred.get("is_trained_model", False),
            "inference_source": inference_source,
            "confidence": round(final_confidence, 3),
            "inference_duration_ms": pred.get("inference_duration_ms"),
            "result": result_payload,
            "rejection_reason": human_review_reason,
            "error_message": None,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @classmethod
    def compare_proof_images(cls, original_bytes_or_b64, after_bytes_or_b64):
        return ProofComparator.compare_proofs(original_bytes_or_b64, after_bytes_or_b64)

    @classmethod
    def triage_report(
        cls,
        report_type,
        ai_category=None,
        is_overflowing=False,
        fill_percentage=None,
        hours_elapsed=0.0,
        address_text="",
    ):
        return TriageEngine.calculate_priority_score(
            report_type=report_type,
            ai_category=ai_category,
            is_overflowing=is_overflowing,
            fill_percentage=fill_percentage,
            hours_elapsed=hours_elapsed,
            address_text=address_text,
        )

    @classmethod
    def detect_duplicate_reports(
        cls,
        candidate_report,
        existing_reports,
        max_distance_meters=150.0,
        max_hours_diff=48.0,
    ):
        return TriageEngine.detect_duplicates(
            candidate_report=candidate_report,
            existing_reports=existing_reports,
            max_distance_meters=max_distance_meters,
            max_hours_diff=max_hours_diff,
        )

    @classmethod
    def analyze_hotspots(cls, reports, cluster_radius_meters=300.0):
        return HotspotForecaster.analyze_hotspots(reports, cluster_radius_meters=cluster_radius_meters)

    @classmethod
    def forecast_demand(cls, collection_history):
        return HotspotForecaster.forecast_demand(collection_history)

    @classmethod
    def detect_collection_anomalies(cls, schedules, route_stops):
        return TriageEngine.detect_missed_collection_anomalies(schedules, route_stops)
