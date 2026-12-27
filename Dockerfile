FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8765

RUN useradd --create-home --shell /bin/sh appuser

WORKDIR /app

RUN pip install --no-cache-dir edge-tts

COPY backend/ ./backend/
COPY static/ ./static/
COPY run.py ./run.py

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import os, urllib.request; port = os.environ.get('PORT', '8765'); urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=3).read()"

CMD ["python3", "run.py", "--host", "0.0.0.0", "--no-open"]
