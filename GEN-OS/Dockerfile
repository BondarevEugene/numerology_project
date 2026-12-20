FROM python:3.12-slim AS reference
WORKDIR /app
COPY genos_workspace ./genos_workspace
COPY datasets/onet/onet30_3_text.zip ./datasets/onet/
COPY datasets/esco/esco_v1_2_1.zip ./datasets/esco/
COPY datasets/digcomp/digcomp_3_0_2025_11_24.jsonld.gz ./datasets/digcomp/
RUN python -m genos_workspace --import-only --catalog-db /app/reference.sqlite3 --progress-db /tmp/unused-progress.sqlite3

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-pilot.txt .
RUN pip install --no-cache-dir -r requirements-pilot.txt
COPY genos_workspace ./genos_workspace
COPY --from=reference /app/reference.sqlite3 ./reference.sqlite3
CMD ["python", "-m", "genos_workspace.pilot"]
