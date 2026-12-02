FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    WEBHOOK_PORT=8502

WORKDIR /app

# Install minimal runtime packages (curl for healthcheck, tzdata for Asia/Ho_Chi_Minh)
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl tzdata \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user & persistent data directories
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data/avatars /app/data/bill_images \
    && chown -R appuser:appuser /app

# Install Python dependencies first for better Docker layer caching
COPY requirements.txt /app/requirements.txt
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt

# Copy application source & static assets
COPY --chown=appuser:appuser app.py /app/app.py
COPY --chown=appuser:appuser .streamlit /app/.streamlit
COPY --chown=appuser:appuser assets /app/assets
COPY --chown=appuser:appuser pages /app/pages
COPY --chown=appuser:appuser src /app/src
COPY --chown=appuser:appuser ui /app/ui
COPY --chown=appuser:appuser data/sample_transactions.csv /app/data/sample_transactions.csv

USER appuser

EXPOSE 8501 8502

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8501/_stcore/health || exit 1

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
