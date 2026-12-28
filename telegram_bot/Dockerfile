FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates fonts-dejavu-core tzdata && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NUMEROLOGY_LOCALIZED_READY=uk,en
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY numerology_bot ./numerology_bot
RUN python -c "from numerology_bot.localized_catalog import DRAFT_ROOT, ROOT, _approved; [_approved(DRAFT_ROOT, locale, ROOT) for locale in ('uk','en')]"
USER 65532:65532
CMD ["python", "-m", "numerology_bot"]
