FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CAREOPS_DB=/data/careops.sqlite3
WORKDIR /app
COPY pyproject.toml ./
COPY compass ./compass
RUN pip install --no-cache-dir . && mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 3000
VOLUME ["/data"]
HEALTHCHECK CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:3000/healthz', timeout=3)"
CMD ["uvicorn", "compass.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "3000"]
