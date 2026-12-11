import os
from dotenv import load_dotenv

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT_DIR = os.path.dirname(_BACKEND_DIR)

# Load backend/.env first (if present), then fall back to project-root .env
load_dotenv(os.path.join(_BACKEND_DIR, ".env"), override=False)
load_dotenv(os.path.join(_ROOT_DIR, ".env"), override=False)


class Config:
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "smart-waste-dev-secret-key-3912048")
    APP_ENV = os.environ.get("APP_ENV", "development")
    CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ALLOWED_ORIGINS", "*")

    # Supabase Configuration
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
    SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

    # Cloudinary Configuration
    CLOUDINARY_CLOUD_NAME = os.environ.get("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY = os.environ.get("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET = os.environ.get("CLOUDINARY_API_SECRET", "")

    # Routing Configuration
    OSRM_BASE_URL = os.environ.get("OSRM_BASE_URL", "https://router.project-osrm.org")

    # Hybrid AI & Gemini Vision Configuration (Server-side only; never exposed to frontend)
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_VISION_MODEL = os.environ.get("GEMINI_VISION_MODEL", "gemini-3.5-flash-lite").strip()
    AI_CONFIDENCE_THRESHOLD = float(os.environ.get("AI_CONFIDENCE_THRESHOLD", "0.60"))
    AI_MULTI_MATERIAL_MARGIN = float(os.environ.get("AI_MULTI_MATERIAL_MARGIN", "0.18"))
    MAX_CLASSIFY_IMAGE_BYTES = int(os.environ.get("MAX_CLASSIFY_IMAGE_BYTES", str(8 * 1024 * 1024)))
    PUBLIC_CLASSIFY_RATE_LIMIT_PER_MIN = int(os.environ.get("PUBLIC_CLASSIFY_RATE_LIMIT_PER_MIN", "30"))

    # File Storage
    UPLOAD_FOLDER = os.path.join(_BACKEND_DIR, "uploads")

    # Public Tracking Base URL for QR codes
    PUBLIC_WEB_BASE_URL = os.environ.get("PUBLIC_WEB_BASE_URL", "http://localhost:5173")
