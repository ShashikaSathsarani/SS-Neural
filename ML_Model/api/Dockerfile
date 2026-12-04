# SS Neural ML predictor (TensorFlow LSTM, CPU only) and monthly retrain tool.
# models/, data/ and logs/ are mounted from the host (see docker-compose.yml),
# so a retrain updates the model the predictor serves.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TF_CPP_MIN_LOG_LEVEL=2 \
    PROJECT_ROOT=/srv/ml

WORKDIR /srv/ml

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY api ./api
COPY src ./src

RUN useradd --create-home --uid 10001 ssneural \
 && mkdir -p models data logs \
 && chown -R ssneural /srv/ml
USER ssneural

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=8)" || exit 1

CMD ["uvicorn", "api.predictor:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
