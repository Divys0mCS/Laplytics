FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 racepulse
COPY . .
USER racepulse
EXPOSE 8000
CMD ["sh", "-c", "python -m scripts.serve_historical --check && alembic upgrade head && exec python -m scripts.serve_historical"]
