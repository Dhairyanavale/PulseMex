FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
# EXTRAS=cloud (default): PostgreSQL + Redis + S3 drivers.  EXTRAS=lan: SQLite-only, smaller image.
ARG EXTRAS=cloud
# pg_dump is only needed for `python -m app.cli backup` against PostgreSQL.
ARG WITH_PG_CLIENT=true
RUN if [ "$WITH_PG_CLIENT" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*; fi
COPY requirements.txt requirements-cloud.txt ./
RUN pip install --no-cache-dir -r $([ "$EXTRAS" = "cloud" ] && echo requirements-cloud.txt || echo requirements.txt)
COPY app ./app
COPY frontend ./frontend
COPY seed_demo.py ./
RUN useradd -m -u 10001 app && mkdir -p /data/objects && chown -R app /data
USER app
ENV DB_PATH=/data/pulsemex.db LOCAL_STORAGE_DIR=/data/objects APP_ENV=production PORT=8080 \
    WEB_CONCURRENCY=1 FORWARDED_ALLOW_IPS=127.0.0.1
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/api/health/live')"
# Any WEB_CONCURRENCY is safe: sessions are JWT, lockouts/rate limits are in Redis/the DB, files in object storage.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers ${WEB_CONCURRENCY} --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS}\""]
