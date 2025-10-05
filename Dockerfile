# --- Dockerfile (replace your current one) ---
FROM python:3.13.5-slim

# Avoid interactive tz dialogs during apt
ENV DEBIAN_FRONTEND=noninteractive

# Workdir
WORKDIR /app

# Install system deps AS ROOT (must be before switching user)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
 && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt ./requirements.txt

# Install Python deps (still as root)
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt

# Copy your app code
COPY src/ ./src/
# (Optional) copy other top-level packages/folders if needed:
# COPY config/ ./config/
# COPY agents/ ./agents/
# COPY workflow/ ./workflow/
# COPY integrations/ ./integrations/
# COPY memory/ ./memory/
# COPY data/ ./data/

# Create non-root user and make HOME writable
RUN useradd -m -u 1000 appuser \
 && mkdir -p /home/appuser/.streamlit \
 && chown -R appuser:appuser /home/appuser /app

# Runtime env
ENV HOME=/home/appuser \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    PYTHONPATH=/app:/app/src \
    PORT=7860

# Switch to non-root for running the app
USER appuser

# Expose Spaces port (docs only; Spaces routes to $PORT)
EXPOSE 7860

# Healthcheck uses $PORT
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s \
  CMD curl -fsS "http://127.0.0.1:${PORT}/_stcore/health" || exit 1

# IMPORTANT: use shell form so $PORT expands
CMD sh -lc 'streamlit run src/streamlit_app.py --server.address=0.0.0.0 --server.port=${PORT}'
