FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /srv

COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ml.txt

COPY scripts ./scripts
RUN python -m scripts.generar_datos_sinteticos --output /tmp/safe-model-training.csv \
    && python -m scripts.entrenamiento_riesgo --csv /tmp/safe-model-training.csv \
    && rm /tmp/safe-model-training.csv
COPY app ./app
COPY migrations ./migrations
COPY questionnaires ./questionnaires
COPY alembic.ini .

RUN useradd --create-home --uid 10001 gsti
USER gsti

EXPOSE 8000
# Un solo worker: el bus de eventos del WebSocket vive en memoria (ver app/services/realtime.py)
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers"]
