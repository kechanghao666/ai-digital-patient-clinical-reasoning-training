ARG PYTHON_IMAGE=python:3.11-slim-bookworm
FROM ${PYTHON_IMAGE}
WORKDIR /srv/clinical
COPY requirements.lock .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.lock
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/srv/clinical/backend APP_DATA_DIR=/srv/data APP_AUTH_MODE=local APP_ENV=production NEXENT_MODE=simulator
RUN groupadd -g 10001 clinical && useradd -M -u 10001 -g clinical clinical && mkdir -p /srv/data && chown 10001:10001 /srv/data
COPY backend/app backend/app
COPY cases cases
COPY knowledge knowledge
COPY web/dist web/dist
COPY scripts scripts
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3).close()"]
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
