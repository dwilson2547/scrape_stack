FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
# The migrations (run as `python -m app.migrate` by the chart's migration job) ship in the same image.
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY main.py .
COPY docker-config.yaml ./config.yaml

RUN mkdir -p /data/filecache /tmp/filecache

EXPOSE 8030

CMD ["python", "main.py", "--config", "config.yaml"]
