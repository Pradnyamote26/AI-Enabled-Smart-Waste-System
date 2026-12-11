import io
import os
import json
import time
import base64
import logging
import requests
import numpy as np
from PIL import Image, ImageFilter, ImageStat

from app.config import Config

logger = logging.getLogger(__name__)

# Lazy-loaded ML runtime handles so importing this module at server startup
# does not allocate hundreds of MB of RAM before an AI endpoint is called.
HAS_TORCH = False
torch = None
nn = None
transforms = None
mobilenet_v3_small = None

HAS_ONNX = False
ort = None


def _ensure_torch():
    """Import PyTorch and TorchVision on demand."""
    global HAS_TORCH, torch, nn, transforms, mobilenet_v3_small
    if torch is not None:
        return True
    try:
        import torch as _torch
        import torch.nn as _nn
        import torchvision.transforms as _transforms
        from torchvision.models import mobilenet_v3_small as _mobilenet_v3_small

        torch = _torch
        nn = _nn
        transforms = _transforms
        mobilenet_v3_small = _mobilenet_v3_small
        HAS_TORCH = True
        return True
    except ImportError:
        HAS_TORCH = False
        return False


def _ensure_onnx():
    """Import ONNX Runtime on demand."""
    global HAS_ONNX, ort
    if ort is not None:
        return True
    try:
        import onnxruntime as _ort

        ort = _ort
        HAS_ONNX = True
        return True
    except ImportError:
        HAS_ONNX = False
        return False

MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "models"))
WEIGHTS_PATH = os.path.join(MODELS_DIR, "ecovision_wastenet_mobilenetv3.pt")
ONNX_WEIGHTS_PATH = os.path.join(MODELS_DIR, "ecovision_wastenet_mobilenetv3.onnx")
CLASS_MAP_PATH = os.path.join(MODELS_DIR, "class_mapping.json")
EVAL_RESULTS_PATH = os.path.join(MODELS_DIR, "evaluation_results.json")
METADATA_PATH = os.path.join(MODELS_DIR, "model_metadata.json")


class WasteClassifier:
    """
    EcoVision-WasteNet Waste Classifier
    Integrates a trained MobileNetV3-Small deep learning model fine-tuned on TrashNet
    (GLASS, PAPER, PLASTIC, METAL, ORGANIC).
    Explicitly flags unsupported classes (HAZARDOUS) and low-confidence / poor-quality images
    for secondary analysis or human review rather than forcing unreliable predictions.
    """

    MODEL_NAME = "EcoVision-WasteNet"
    MODEL_VERSION = "v3.0-mobilenetv3-small"
    ARCHITECTURE = "MobileNetV3-Small"
    CLASSES = ["ORGANIC", "PLASTIC", "PAPER", "METAL", "GLASS", "HAZARDOUS"]

    def __init__(self, weights_path: str | None = None, class_map_path: str | None = None):
        self._weights_path = weights_path or WEIGHTS_PATH
        self._class_map_path = class_map_path or CLASS_MAP_PATH
        # Always initialize heuristic baseline weights for parameter inspection and emergency fallback
        self._init_heuristic_classifier()
        self._load_trained_model_or_fallback()

    def _load_trained_model_or_fallback(self):
        """
        Attempts to load the trained PyTorch MobileNetV3 artifact (or ONNX Runtime artifact).
        If weights or runtime are unavailable, activates the explicitly documented development fallback.
        """
        self.is_trained_model = False
        self.torch_model = None
        self.onnx_session = None
        self.load_error = None
        self.target_classes = ["GLASS", "PAPER", "PLASTIC", "METAL", "ORGANIC"]
        self.idx_to_class = {0: "GLASS", 1: "PAPER", 2: "PLASTIC", 3: "METAL", 4: "ORGANIC"}

        if os.path.exists(self._class_map_path):
            try:
                with open(self._class_map_path, "r", encoding="utf-8") as f:
                    cmap = json.load(f)
                    self.target_classes = cmap.get("target_classes", self.target_classes)
                    self.idx_to_class = {int(k): v for k, v in cmap.get("idx_to_class", {}).items()}
            except Exception as e:
                logger.warning("Failed to read class_mapping.json: %s", e)

        # 1. Primary PyTorch MobileNetV3-Small Artifact
        if os.path.exists(self._weights_path) and os.path.exists(self._class_map_path) and _ensure_torch():
            try:
                model = mobilenet_v3_small(weights=None)
                num_ftrs = model.classifier[3].in_features
                model.classifier[3] = nn.Linear(num_ftrs, len(self.target_classes))

                state_dict = torch.load(self._weights_path, map_location="cpu", weights_only=True)
                model.load_state_dict(state_dict)
                model.eval()

                self.torch_model = model
                self.is_trained_model = True
                self.MODEL_NAME = "EcoVision-WasteNet"
                self.MODEL_VERSION = "v3.0-mobilenetv3-small"
                self.deployment_mode = "TRAINED_PYTORCH_ARTIFACT"
                self.eval_transform = transforms.Compose([
                    transforms.Resize((224, 224)),
                    transforms.ToTensor(),
                    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
                ])
                return
            except Exception as e:
                self.load_error = str(e)
                logger.warning("Failed to load PyTorch trained weights (%s). Checking alternatives.", e)

        # 2. Optional ONNX Runtime MobileNetV3-Small Artifact
        if os.path.exists(ONNX_WEIGHTS_PATH) and os.path.exists(self._class_map_path) and _ensure_onnx():
            try:
                self.onnx_session = ort.InferenceSession(ONNX_WEIGHTS_PATH, providers=["CPUExecutionProvider"])
                self.is_trained_model = True
                self.MODEL_NAME = "EcoVision-WasteNet"
                self.MODEL_VERSION = "v3.0-mobilenetv3-small-onnx"
                self.deployment_mode = "TRAINED_ONNX_ARTIFACT"
                return
            except Exception as e:
                self.load_error = str(e)
                logger.warning("Failed to load ONNX trained model (%s).", e)

        # 3. Explicit Development Heuristic Fallback (never disguised as trained ML)
        if not HAS_TORCH and not HAS_ONNX:
            self.load_error = "PyTorch / ONNX Runtime packages are not installed in the active environment."
        elif not os.path.exists(self._weights_path):
            self.load_error = f"Trained weights file not found at {self._weights_path}."

        self.MODEL_NAME = "EcoVision-WasteNet"
        self.MODEL_VERSION = "v2.0-rf-cv"
        self.deployment_mode = "HEURISTIC_DEVELOPMENT_FALLBACK"

    def _init_heuristic_classifier(self):
        """
        Initializes handcrafted linear projection weights across 12 computer vision feature domains
        for development fallback when model weights artifact is absent.
        """
        self.weights = np.array([
            [ 0.15,  1.85, -1.20,  0.45, -0.10,  0.75,  0.65, -0.20,  0.85,  0.60, -2.10,  2.80],
            [ 0.65, -0.30,  0.75,  1.10,  0.30,  0.20,  1.90,  0.80,  0.50,  0.30,  0.95, -1.80],
            [ 0.85,  0.75,  0.30, -0.85, -0.25, -0.40, -1.80,  0.40,  0.30,  0.20, -1.50, -0.90],
            [ 0.10,  0.10,  0.20,  1.60,  0.85, -0.50, -1.50,  1.20,  1.75,  0.80,  3.20, -1.40],
            [-0.40,  0.35,  0.60,  1.40,  0.70,  0.40, -0.60,  1.40,  1.60,  0.90,  2.80, -0.80],
            [ 1.40, -0.80, -0.60,  1.50,  0.50, -0.20,  1.60,  0.50,  1.30,  0.70,  0.40, -1.50],
        ], dtype=np.float64)
        self.biases = np.array([-0.35, 0.10, -0.20, -0.45, -0.50, -0.60], dtype=np.float64)

    @classmethod
    def decode_payload_bytes(cls, data) -> bytes | None:
        """
        Extracts raw bytes from bytes/base64/data-URI payloads for size validation.
        Returns None for PIL Image, file paths, or HTTP URLs.
        """
        if isinstance(data, (bytes, bytearray)):
            return bytes(data)
        if isinstance(data, str):
            data_str = data.strip()
            if data_str.startswith(("http://", "https://")) or os.path.exists(data_str):
                return None
            if data_str.startswith("data:"):
                if "base64," not in data_str:
                    raise ValueError("Invalid data URI format; expected base64-encoded image.")
                header, b64_part = data_str.split("base64,", 1)
                if not header.lower().startswith("data:image/"):
                    raise ValueError("Unsupported file type; only image uploads are accepted.")
                data_str = b64_part
            try:
                return base64.b64decode(data_str, validate=True)
            except Exception:
                return base64.b64decode(data_str)
        return None

    @classmethod
    def load_image(cls, data, max_bytes: int | None = None):
        """
        Safely loads an image from bytes, bytearray, base64 data URI, HTTP URL, or file path.
        """
        if isinstance(data, Image.Image):
            return data.convert("RGB")

        if isinstance(data, (bytes, bytearray)):
            if max_bytes and len(data) > max_bytes:
                raise ValueError(f"Image exceeds maximum allowed size of {round(max_bytes / (1024 * 1024), 1)} MB.")
            img = Image.open(io.BytesIO(data))
            img.verify()
            img = Image.open(io.BytesIO(data))
            return img.convert("RGB")

        if hasattr(data, "read"):
            raw = data.read()
            if max_bytes and len(raw) > max_bytes:
                raise ValueError(f"Image exceeds maximum allowed size of {round(max_bytes / (1024 * 1024), 1)} MB.")
            img = Image.open(io.BytesIO(raw))
            img.verify()
            img = Image.open(io.BytesIO(raw))
            return img.convert("RGB")

        if isinstance(data, str):
            data_str = data.strip()
            if not data_str:
                raise ValueError("Empty image payload.")

            if data_str.startswith("http://") or data_str.startswith("https://"):
                resp = requests.get(data_str, timeout=5)
                resp.raise_for_status()
                if max_bytes and len(resp.content) > max_bytes:
                    raise ValueError(f"Remote image exceeds maximum allowed size of {round(max_bytes / (1024 * 1024), 1)} MB.")
                return Image.open(io.BytesIO(resp.content)).convert("RGB")

            if data_str.startswith("data:"):
                header, b64_body = (data_str.split(",", 1) + [""])[:2]
                if not header.lower().startswith("data:image/"):
                    raise ValueError("Unsupported file format. Please upload a JPG, PNG, or WEBP image.")
                data_str = b64_body

            try:
                decoded = base64.b64decode(data_str, validate=False)
                if max_bytes and len(decoded) > max_bytes:
                    raise ValueError(f"Image exceeds maximum allowed size of {round(max_bytes / (1024 * 1024), 1)} MB.")
                img = Image.open(io.BytesIO(decoded))
                img.verify()
                img = Image.open(io.BytesIO(decoded))
                return img.convert("RGB")
            except ValueError:
                raise
            except Exception:
                if os.path.exists(data_str):
                    return Image.open(data_str).convert("RGB")
                raise ValueError("Could not decode image from provided string payload.")

        raise TypeError(f"Unsupported image input type: {type(data)}")

    def extract_features(self, img):
        """
        Extracts 12-dimensional continuous feature vector for quality guardrails and fallback.
        """
        proc_img = img.resize((224, 224), Image.Resampling.BILINEAR)

        stat = ImageStat.Stat(proc_img)
        mean_r, mean_g, mean_b = stat.mean[:3]

        gray = proc_img.convert("L")
        gray_stat = ImageStat.Stat(gray)
        mean_lum = gray_stat.mean[0]
        std_lum = gray_stat.stddev[0]

        np_gray = np.array(gray, dtype=np.float64)
        skew_lum = float(np.mean(((np_gray - mean_lum) / (std_lum + 1e-5)) ** 3))

        hsv = proc_img.convert("HSV")
        np_hsv = np.array(hsv, dtype=np.float64)
        hsv_stat = ImageStat.Stat(hsv)
        mean_h, mean_s, mean_v = hsv_stat.mean[:3]
        hue_std = float(np.std(np_hsv[:, :, 0]))

        edges = gray.filter(ImageFilter.FIND_EDGES)
        np_edges = np.array(edges, dtype=np.float64) / 255.0
        edge_density = float(np.mean(np_edges))
        high_edge_fraction = float(np.mean(np_edges > 0.25))
        edge_energy = float(np.sum(np_edges ** 2))
        total_energy = float(np.sum((np_gray / 255.0) ** 2)) + 1e-5
        edge_energy_ratio = edge_energy / total_energy

        specular_pixels = np.sum(np_gray > 240.0)
        specular_ratio = float(specular_pixels) / float(224 * 224)

        green_brown_idx = (2.0 * mean_g - mean_r - mean_b) / (mean_g + mean_r + mean_b + 1e-5)
        is_complex_scene = (
            (edge_density * 255.0) >= 36.0
            and high_edge_fraction >= 0.16
            and hue_std >= 52.0
        )

        feat_vector = np.array([
            (mean_r - 128.0) / 64.0,
            (mean_g - 128.0) / 64.0,
            (mean_b - 128.0) / 64.0,
            (std_lum - 40.0) / 20.0,
            skew_lum,
            (mean_h - 128.0) / 64.0,
            (mean_s - 128.0) / 64.0,
            (mean_v - 128.0) / 64.0,
            (edge_density - 0.15) / 0.10,
            (edge_energy_ratio - 0.20) / 0.15,
            (specular_ratio - 0.05) / 0.05,
            green_brown_idx,
        ], dtype=np.float64)

        quality_metrics = {
            "mean_luminance": round(mean_lum, 2),
            "std_luminance": round(std_lum, 2),
            "edge_mean": round(edge_density * 255.0, 2),
            "high_edge_fraction": round(high_edge_fraction, 3),
            "hue_std": round(hue_std, 2),
            "specular_ratio": round(specular_ratio, 3),
            "is_complex_scene": is_complex_scene,
        }

        return feat_vector, quality_metrics

    def _preprocess_onnx(self, img: Image.Image) -> np.ndarray:
        resized = img.resize((224, 224), Image.Resampling.BILINEAR)
        arr = np.array(resized, dtype=np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        normed = (arr - mean) / std
        chw = np.transpose(normed, (2, 0, 1))
        return np.expand_dims(chw, axis=0)

    def predict(self, image_data, max_bytes: int | None = None):
        """
        Executes machine learning inference on the input image.
        Uses the trained MobileNetV3-Small model (PyTorch or ONNX) when available,
        or explicitly documented development fallback.
        """
        t0 = time.perf_counter_ns()
        try:
            img = self.load_image(image_data, max_bytes=max_bytes)
        except Exception as e:
            return {
                "status": "FAILED",
                "error_message": f"Image decoding failed: {str(e)}",
                "model_name": self.MODEL_NAME,
                "model_version": self.MODEL_VERSION,
                "deployment_mode": self.deployment_mode,
                "is_trained_model": self.is_trained_model,
                "confidence": 0.0,
                "primary_category": "UNKNOWN",
                "category_probabilities": {},
                "quality": {"is_valid": False, "is_acceptable": False, "quality_issues": ["Invalid or corrupted image."]},
            }

        w, h = img.size
        feat_vector, q_metrics = self.extract_features(img)

        # Quality guardrails (honest pixel/edge measurements)
        is_too_dark = q_metrics["mean_luminance"] < 25.0
        is_too_bright = q_metrics["mean_luminance"] > 245.0
        is_blurry = q_metrics["edge_mean"] < 6.0
        is_uniform_or_blank = q_metrics["std_luminance"] < 6.0 and q_metrics["edge_mean"] < 4.0

        quality_issues = []
        if is_too_dark:
            quality_issues.append("Image is too dark / underexposed. Please capture in better lighting.")
        if is_too_bright:
            quality_issues.append("Image is overexposed / washed out. Avoid direct glare and retake.")
        if is_uniform_or_blank:
            quality_issues.append("Image appears blank or uniform without visible waste items.")
        elif is_blurry:
            quality_issues.append("Image appears blurry or out of focus. Hold steady and retake for sharper classification.")

        quality = {
            "is_valid": True,
            "dimensions": f"{w}x{h}",
            "mean_luminance": q_metrics["mean_luminance"],
            "sharpness_score": round(min(1.0, q_metrics["edge_mean"] / 25.0), 3),
            "too_dark": is_too_dark,
            "too_bright": is_too_bright,
            "blurry": is_blurry,
            "is_uniform_or_blank": is_uniform_or_blank,
            "is_acceptable": not (is_too_dark or is_too_bright or is_uniform_or_blank or is_blurry),
            "quality_issues": quality_issues,
        }

        # Deterministic rejection of blank/uniform/unreadable images
        if is_uniform_or_blank or is_too_dark or is_too_bright:
            duration_ms = round((time.perf_counter_ns() - t0) / 1_000_000.0, 2)
            reason = (
                "Image is pitch black / too dark."
                if is_too_dark
                else "Image is overexposed/blown white."
                if is_too_bright
                else "Image is a uniform flat color/blank surface without discernible waste items."
            )
            return {
                "status": "NEEDS_HUMAN_REVIEW",
                "model_name": self.MODEL_NAME,
                "model_version": self.MODEL_VERSION,
                "deployment_mode": self.deployment_mode,
                "is_trained_model": self.is_trained_model,
                "primary_category": "UNKNOWN",
                "confidence": 0.15,
                "inference_duration_ms": duration_ms,
                "category_probabilities": {c: round(1.0 / len(self.CLASSES), 3) for c in self.CLASSES},
                "quality": quality,
                "is_multi_material": False,
                "prob_margin": 0.0,
                "top_candidates": [],
                "needs_secondary_analysis": False,
                "rejection_reason": reason,
                "error_message": None,
            }

        conf_threshold = Config.AI_CONFIDENCE_THRESHOLD
        multi_margin = Config.AI_MULTI_MATERIAL_MARGIN

        # --- A. Trained MobileNetV3 PyTorch or ONNX Inference ---
        if self.is_trained_model and (self.torch_model is not None or self.onnx_session is not None):
            try:
                if self.torch_model is not None:
                    _ensure_torch()
                    tensor = self.eval_transform(img).unsqueeze(0)
                    with torch.no_grad():
                        logits = self.torch_model(tensor)
                        probs = torch.softmax(logits, dim=1).squeeze(0).cpu().numpy()
                else:
                    inp = self._preprocess_onnx(img)
                    input_name = self.onnx_session.get_inputs()[0].name
                    logits = self.onnx_session.run(None, {input_name: inp})[0][0]
                    exp_l = np.exp(logits - np.max(logits))
                    probs = exp_l / np.sum(exp_l)

                cat_probs = {}
                for idx, prob in enumerate(probs):
                    cls_name = self.idx_to_class.get(idx, f"CLASS_{idx}")
                    cat_probs[cls_name] = round(float(prob), 3)

                # HAZARDOUS is explicitly unrepresented in TrashNet
                cat_probs["HAZARDOUS"] = 0.0

                sorted_items = sorted(
                    [(self.idx_to_class.get(i, "UNKNOWN"), float(p)) for i, p in enumerate(probs)],
                    key=lambda x: x[1],
                    reverse=True,
                )
                top_category, top_prob = sorted_items[0]
                second_prob = sorted_items[1][1] if len(sorted_items) > 1 else 0.0
                prob_margin = round(top_prob - second_prob, 3)
                top_confidence = round(top_prob, 3)

                # Detect multi-material / mixed ambiguity or complex out-of-distribution outdoor waste scene
                is_complex_scene = bool(q_metrics.get("is_complex_scene", False))
                is_multi_material = (
                    is_complex_scene
                    or (top_prob < 0.65 and second_prob >= 0.22 and prob_margin < multi_margin)
                )
                needs_review = is_blurry or top_confidence < 0.40 or is_multi_material
                needs_secondary = needs_review or top_confidence < conf_threshold or is_complex_scene

                if top_confidence < 0.35:
                    top_category = "UNKNOWN"

                duration_ms = round((time.perf_counter_ns() - t0) / 1_000_000.0, 2)
                return {
                    "status": "NEEDS_HUMAN_REVIEW" if needs_review else "COMPLETED",
                    "model_name": self.MODEL_NAME,
                    "model_version": self.MODEL_VERSION,
                    "deployment_mode": self.deployment_mode,
                    "is_trained_model": True,
                    "primary_category": top_category,
                    "confidence": top_confidence,
                    "inference_duration_ms": duration_ms,
                    "category_probabilities": cat_probs,
                    "quality": quality,
                    "is_multi_material": is_multi_material,
                    "is_complex_scene": is_complex_scene,
                    "prob_margin": prob_margin,
                    "top_candidates": [
                        {"category": c, "probability": round(p, 3)} for c, p in sorted_items[:3]
                    ],
                    "needs_secondary_analysis": needs_secondary,
                    "unsupported_categories": ["HAZARDOUS"],
                    "rejection_reason": (
                        "Motion blur detected; manual review or clearer photo recommended."
                        if is_blurry
                        else "Complex multi-material outdoor waste scene detected; secondary vision analysis or manual review recommended."
                        if is_complex_scene
                        else "Ambiguous or multi-material scene detected; manual review recommended."
                        if is_multi_material
                        else "Low confidence prediction; manual supervisor review recommended."
                        if needs_review
                        else None
                    ),
                    "error_message": None,
                }
            except Exception as e:
                logger.error("Trained MobileNetV3 inference error: %s", e)
                return {
                    "status": "FAILED",
                    "error_message": f"Trained model inference failed: {str(e)}",
                    "model_name": self.MODEL_NAME,
                    "model_version": self.MODEL_VERSION,
                    "deployment_mode": self.deployment_mode,
                    "is_trained_model": False,
                    "confidence": 0.0,
                    "primary_category": "UNKNOWN",
                    "category_probabilities": {},
                    "quality": quality,
                }

        # --- B. Explicit Development Heuristic Fallback (NOT trained ML) ---
        logits = np.dot(self.weights, feat_vector) + self.biases
        exp_logits = np.exp(logits - np.max(logits))
        probabilities = exp_logits / np.sum(exp_logits)

        cat_probs = {self.CLASSES[i]: round(float(probabilities[i]), 3) for i in range(len(self.CLASSES))}
        sorted_items = sorted(cat_probs.items(), key=lambda x: x[1], reverse=True)
        top_category, top_prob = sorted_items[0]
        second_prob = sorted_items[1][1] if len(sorted_items) > 1 else 0.0
        prob_margin = round(top_prob - second_prob, 3)
        top_confidence = round(float(top_prob), 3)

        is_multi_material = top_prob < 0.65 and second_prob >= 0.20 and prob_margin < multi_margin
        needs_review = True  # Always flag fallback predictions for human review / Gemini secondary
        if top_confidence < 0.30:
            top_category = "UNKNOWN"

        duration_ms = round((time.perf_counter_ns() - t0) / 1_000_000.0, 2)
        return {
            "status": "NEEDS_HUMAN_REVIEW" if needs_review else "COMPLETED",
            "model_name": self.MODEL_NAME,
            "model_version": self.MODEL_VERSION,
            "deployment_mode": self.deployment_mode,
            "is_trained_model": False,
            "deployment_warning": self.load_error or "Running heuristic fallback; trained MobileNetV3 artifact inactive.",
            "primary_category": top_category,
            "confidence": top_confidence,
            "inference_duration_ms": duration_ms,
            "category_probabilities": cat_probs,
            "quality": quality,
            "is_multi_material": is_multi_material,
            "prob_margin": prob_margin,
            "top_candidates": [
                {"category": c, "probability": round(p, 3)} for c, p in sorted_items[:3]
            ],
            "needs_secondary_analysis": True,
            "unsupported_categories": ["HAZARDOUS"],
            "rejection_reason": "Trained neural network unavailable (heuristic fallback active). Human review recommended.",
            "error_message": None,
        }

    def evaluate_fill_and_overflow(self, image_data, report_type="OVERFLOWING_BIN"):
        """
        Evaluates fill level percentage and overflow flags.
        Distinguishes between containerized dustbins and open street litter.
        Notice: Uses an experimental edge-density texture heuristic, not volumetric ground truth.
        """
        if report_type not in ["OVERFLOWING_BIN", "DUSTBIN_DAMAGE"]:
            return {
                "fill_level_percentage": None,
                "fill_state": "NOT_APPLICABLE",
                "is_overflowing": False,
                "confidence": 0.90,
                "notes": "Report is for loose/scattered ground waste; container volume estimation is not applicable.",
            }

        try:
            img = self.load_image(image_data)
        except Exception:
            return {
                "fill_level_percentage": None,
                "fill_state": "UNAVAILABLE",
                "is_overflowing": False,
                "confidence": 0.0,
                "notes": "Failed to decode image for fill analysis.",
            }

        w, h = img.size
        if w < 16 or h < 16:
            return {
                "fill_level_percentage": None,
                "fill_state": "UNCERTAIN",
                "is_overflowing": False,
                "confidence": 0.20,
                "notes": "Image resolution too low for container fill segmentation.",
            }

        gray = img.convert("L")
        edges = gray.filter(ImageFilter.FIND_EDGES)
        np_edges = np.array(edges, dtype=np.float64) / 255.0

        half_h = max(1, h // 2)
        upper_slice = np_edges[:half_h, :]
        lower_slice = np_edges[half_h:, :]

        upper_edge_mean = float(np.mean(upper_slice)) * 255.0 if upper_slice.size > 0 else 0.0
        lower_edge_mean = float(np.mean(lower_slice)) * 255.0 if lower_slice.size > 0 else 0.0

        if np.isnan(upper_edge_mean):
            upper_edge_mean = 0.0
        if np.isnan(lower_edge_mean):
            lower_edge_mean = 0.0

        if upper_edge_mean < 4.0 and lower_edge_mean < 4.0:
            return {
                "fill_level_percentage": None,
                "fill_state": "UNCERTAIN",
                "is_overflowing": False,
                "confidence": 0.35,
                "notes": "Image lacks sufficient edge details to reliably calculate container fill load.",
            }

        raw_fill = int(lower_edge_mean * 2.2 + upper_edge_mean * 1.9)
        fill_percentage = int(np.clip(raw_fill, 15, 100))

        is_overflowing = (upper_edge_mean > 14.0 and fill_percentage >= 70) or (fill_percentage >= 88)
        fill_state = (
            "OVERFLOWING"
            if is_overflowing
            else ("HIGH" if fill_percentage >= 75 else ("MEDIUM" if fill_percentage >= 45 else "LOW"))
        )

        return {
            "fill_level_percentage": fill_percentage,
            "fill_state": fill_state,
            "is_overflowing": is_overflowing,
            "upper_edge_density": round(float(upper_edge_mean), 1),
            "lower_edge_density": round(float(lower_edge_mean), 1),
            "confidence": round(min(0.92, 0.65 + (0.15 if is_overflowing else 0.05)), 2),
            "notes": f"Container assessed at {fill_percentage}% load via experimental edge-density heuristic ({fill_state.lower()}). Notice: not a volumetric sensor measurement.",
        }
