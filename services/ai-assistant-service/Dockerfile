# Build context: repository root  ->  docker build -f services/ai-assistant-service/Dockerfile -t insurasafe/ai-assistant-service .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv

FROM base AS deps
COPY libs/insurasafe-common /libs/insurasafe-common
RUN pip install "/libs/insurasafe-common[otel]"
COPY services/ai-assistant-service/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

FROM deps AS runtime
COPY services/ai-assistant-service/app ./app
COPY services/ai-assistant-service/alembic.ini ./alembic.ini
COPY services/ai-assistant-service/migrations ./migrations
RUN useradd --system --uid 10001 --no-create-home app && chown -R app /srv
USER 10001
EXPOSE 8014
ENV PORT=8014
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8014/health/live', timeout=2).status==200 else 1)"
CMD ["sh", "-c", "if [ \"$RUN_MIGRATIONS\" = \"true\" ]; then alembic upgrade head; fi && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
