# Soundora Audio Resolver — deployment image (Render / Koyeb / any Docker host).
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates unzip \
    && curl -fsSL https://deno.land/install.sh | sh \
    && ln -sf /root/.deno/bin/deno /usr/local/bin/deno \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

ENV SOUNDORA_CACHE_DIR=/app/audio_cache
ENV PORT=8000
ENV CI=true

EXPOSE 8000

# Render injects $PORT; listen on it while keeping 8000 for local runs.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
