"""Configurações carregadas do ambiente."""

import os
import secrets

from dotenv import load_dotenv

load_dotenv()


class Config:
    APP_ENV = (os.getenv("APP_ENV", "production").strip().lower() or "production")
    SECRET_KEY = (os.getenv("SECRET_KEY") or "").strip() or None
    if not SECRET_KEY and APP_ENV == "production":
        raise RuntimeError("SECRET_KEY deve ser definida no ambiente de produção.")
    SECRET_KEY = SECRET_KEY or secrets.token_urlsafe(48)
    MONGO_URI = os.getenv("MONGO_URI") or "mongodb://localhost:27017"
    MONGO_DATABASE = os.getenv("MONGO_DATABASE", "controle_almocos")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = APP_ENV == "production"
