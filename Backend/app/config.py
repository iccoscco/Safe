"""Configuración central leída de variables de entorno (.env)."""
from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True,
    )

    app_name: str = "GSTI Backend"
    environment: str = "development"

    # Conexión de la API (rol gsti_api). Formato SQLAlchemy async.
    database_url: str = "postgresql+asyncpg://gsti_api:gsti_api@localhost:5432/gsti"
    db_null_pool: bool = False  # True en pruebas: sin pool compartido entre event loops

    # Firma de JWT del personal (dashboard). Cambiar en producción.
    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me", min_length=32)
    jwt_expire_minutes: int = 8 * 60
    google_client_id: str = ""

    @field_validator("google_client_id", mode="before")
    @classmethod
    def _validate_google_client_id(cls, value: str) -> str:
        value = value.strip()
        if value and not value.endswith(".apps.googleusercontent.com"):
            raise ValueError("Debe ser un Client ID de aplicación web de Google")
        return value

    # Clave Fernet (base64 urlsafe, 32 bytes) para cifrar datos de identidad.
    # NUNCA se guarda en la base de datos. Generar con:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    identity_encryption_key: str = ""
    # Secreto para el HMAC del código de estudiante (búsqueda sin descifrar).
    identity_hmac_key: str = "dev-only-hmac-key-change-me"

    auth_account_attempts: int = Field(default=5, ge=1)
    auth_account_window_seconds: int = Field(default=900, ge=1)
    auth_source_attempts: int = Field(default=60, ge=1)
    auth_registration_attempts: int = Field(default=15, ge=1)
    auth_source_window_seconds: int = Field(default=300, ge=1)

    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_model: str = "deepseek-flash"
    chat_requests_per_account_per_minute: int = Field(default=6, ge=1)
    chat_requests_per_day: int = Field(default=100, ge=1)

    @model_validator(mode="after")
    def require_deployed_secrets(self):
        if self.environment.strip().lower() not in {"staging", "pilot", "production"}:
            return self
        secrets = {
            "JWT_SECRET": self.jwt_secret,
            "IDENTITY_HMAC_KEY": self.identity_hmac_key,
            "IDENTITY_ENCRYPTION_KEY": self.identity_encryption_key,
        }
        for name, value in secrets.items():
            if len(value.strip()) < 32 or value.startswith("dev-only"):
                raise ValueError(f"Configura un valor seguro para {name}")
        if len(set(secrets.values())) != len(secrets):
            raise ValueError("Usa secretos distintos para la firma y las claves de identidad")
        try:
            Fernet(self.identity_encryption_key.encode())
        except ValueError:
            raise ValueError("IDENTITY_ENCRYPTION_KEY debe ser una clave Fernet válida") from None
        return self

    # Zona horaria del estudio: define el inicio de la persona-semana.
    study_timezone: str = "America/Lima"

    # --- Gatillo clínico directo (artículo 3.10 / 4.6.2) ---
    phq9_item9_alert_min: int = 1  # PHQ-9 ítem 9 > 0 -> riesgo alto
    cssrs_bypass_level: int = 3  # C-SSRS nivel de ideación >= 3 -> riesgo alto
    # Umbral de probabilidad del clasificador para "Riesgo alto" (artículo 4.6.1)
    model_high_risk_threshold: float = 0.35
    # --- Instrumentos complementarios (opcionales) ---
    bss_alert_cutoff: int = 1
    flag_adversity_disclosure: bool = True  # adversidades > 0 -> revisión profesional

    # Límites de ingesta
    max_observations_per_batch: int = 5000
    max_clock_skew_minutes: int = 10  # tolerancia para timestamps "en el futuro"

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
