import os
from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_SQLITE_PATH = BASE_DIR / "qmedai.db"
if not DEFAULT_SQLITE_PATH.exists() and (BASE_DIR.parent / "qmedai.db").exists():
    DEFAULT_SQLITE_PATH = BASE_DIR.parent / "qmedai.db"

class Settings(BaseSettings):
    PROJECT_NAME: str = "DocRabta_AI"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Security
    SECRET_KEY: str = os.getenv("SECRET_KEY", "qmedai-production-super-secret-jwt-key-2026-secure-seed-987654321")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE_PATH}")

    # AI services
    AI_LOCAL_SPECIALTY_MODEL: bool = False
    AI_MODEL_SERVICE_URL: str = ""
    AI_SERVICE_TIMEOUT_SECONDS: float = 15.0
    AI_FALLBACK_PROVIDER: str = "gemini"
    GEMINI_API_URL: str = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GROK_API_URL: str = "https://api.x.ai/v1/chat/completions"
    GROK_API_KEY: str = ""
    GROK_MODEL: str = "grok-3-mini"
    
    # Uploads
    UPLOAD_DIR: str = str(BASE_DIR / "backend" / "uploads" / "credentials")
    
    # CORS
    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]
    
    class Config:
        case_sensitive = True

settings = Settings()
