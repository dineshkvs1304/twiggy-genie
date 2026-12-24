FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
COPY backend/requirements-*.txt ./backend/
RUN python -m pip install --no-cache-dir -r backend/requirements-agent.txt
COPY alembic.ini ./
COPY backend/ ./backend/
RUN python -m compileall -q backend/app
COPY frontend/ ./frontend/
COPY data/raw/*.csv data/raw/*.json ./data/raw/
RUN chmod 0755 /app/data /app/data/raw && chmod 0644 /app/data/raw/*
USER 10001:10001
RUN test -r data/raw/restaurants.json && test -r data/raw/dishes.json
EXPOSE 8000
CMD ["python", "-m", "backend.release"]
