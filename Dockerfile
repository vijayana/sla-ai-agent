# SLA AI Agent dashboard. Ollama is NOT in the image: it runs on the host (OLLAMA_HOST).
FROM python:3.12-slim

ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OLLAMA_HOST=http://host.docker.internal:11434 \
    SLA_DATA_DIR=/data

WORKDIR /app

# Same as CI: no sentence-transformers / torch. The dashboard does not use them (RAG is command line only).
COPY requirements.txt .
RUN grep -v '^sentence-transformers' requirements.txt > requirements-docker.txt \
    && pip install -r requirements-docker.txt

COPY *.py VERSION sla_service_records_300.xlsx ./
# itsm.db is built from the demo spreadsheet, so no database is ever copied in
RUN python setup_db.py

# Non-root user; it owns only the data folder (log, saved answers, feedback), kept on a volume
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data && chown app:app /data
USER app
VOLUME ["/data"]

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"

CMD ["streamlit", "run", "dashboard.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
