"""Inferencia en el backend con el artefacto sintético incluido en la imagen."""

from functools import lru_cache
from pathlib import Path

from app.schemas import ExperimentalPredictionOut, PersonWeekFeatures

MODEL_PATH = Path(__file__).resolve().parents[2] / "scripts" / "models_saved" / "modelo.joblib"


class ModelUnavailable(Exception):
    pass


class NoObservedIndicators(Exception):
    pass


@lru_cache(maxsize=1)
def load_model(path: Path) -> dict:
    try:
        from scripts.ml_service_client import cargar_modelo

        return cargar_modelo(str(path))
    except (ImportError, OSError) as exc:
        raise ModelUnavailable() from exc


def estimate(features: PersonWeekFeatures) -> ExperimentalPredictionOut:
    artifact = load_model(MODEL_PATH)
    from scripts.entrenamiento_riesgo import ALIAS
    from scripts.ml_service_client import construir_predicciones

    row = features.model_dump()
    observed = sum(any(row.get(alias) is not None for alias in ALIAS[name]) for name in artifact["features"])
    if not observed:
        raise NoObservedIndicators()

    predictions, _ = construir_predicciones([row], artifact, aplicar_gatillo=False)
    return ExperimentalPredictionOut(
        **predictions[0], observed_indicators=observed, total_indicators=len(artifact["features"]),
    )
