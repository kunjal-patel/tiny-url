FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
RUN pip install --no-cache-dir -e .
EXPOSE 8000
CMD ["sh", "-c", "ALEMBIC_DATABASE_URL=postgresql+psycopg2://postgres:postgres@db:5432/urlshortener alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
