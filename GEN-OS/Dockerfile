FROM python:3.12-slim AS reference
WORKDIR /app
COPY genos_workspace ./genos_workspace
COPY datasets ./datasets
RUN python -m genos_workspace --import-only --catalog-db /app/reference.sqlite3 --progress-db /tmp/unused-progress.sqlite3

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-pilot.txt .
RUN pip install --no-cache-dir -r requirements-pilot.txt
COPY genos_workspace ./genos_workspace
COPY --from=reference /app/reference.sqlite3 ./reference.sqlite3
CMD ["python", "-m", "genos_workspace.pilot"]
