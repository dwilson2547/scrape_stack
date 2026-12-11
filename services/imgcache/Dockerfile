FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
# The migrations (run as `python -m app.migrate` by the chart's migration job) ship in the same image.
COPY alembic.ini ./
COPY migrations/ ./migrations/

EXPOSE 8010

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010"]
