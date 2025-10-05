FROM python:3.13.5-slim

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# Install system deps as root
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl git \
 && rm -rf /var/lib/apt/lists/*

# Copy and install Python deps
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt

# ⬅️ COPY EVERYTHING (includes src, config, agents, workflow, integrations, memory, data…)
COPY . .

# Create a non-root user and writable HOME
RUN useradd -m -u 1000 appuser \
 && mkdir -p /home/appuser/.streamlit \
 && chown -R appuser:appuser /home/appuser /app

# Runtime env
ENV HOME=/home/appuser \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_HEADLESS=true \
    PYTHONPATH=/app:/app/src \
    PORT=7860

USER appuser
EXPOSE 7860

# Keep it simple: NO custom HEALTHCHECK (Spaces will check the port itself)
CMD sh -lc 'streamlit run src/streamlit_app.py --server.address=0.0.0.0 --server.port=${PORT}'
