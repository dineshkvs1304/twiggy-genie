FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
COPY backend/requirements-*.txt ./backend/
RUN python -m pip install --no-cache-dir -r backend/requirements-agent.txt
COPY alembic.ini ./
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY --chmod=644 data/raw/*.csv data/raw/*.json ./data/raw/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "backend.release"]
