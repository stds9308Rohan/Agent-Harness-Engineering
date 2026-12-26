FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000

COPY pyproject.toml README.md ./
COPY workshop_utils ./workshop_utils
COPY harness_lab ./harness_lab
COPY app ./app
COPY eval ./eval
COPY skills ./skills
COPY docs ./docs
COPY scripts ./scripts
COPY agenda.md ./
COPY opening-demo/data ./opening-demo/data
COPY opening-demo/skills ./opening-demo/skills
COPY opening-demo/recordings ./opening-demo/recordings
COPY opening-demo/out ./opening-demo/out

RUN pip install --no-cache-dir -e ".[studio]"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

CMD ["python", "-m", "app.server"]
