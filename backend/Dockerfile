FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
# The commit this image was built from, so /api/health can say which build is serving. Passed by the api-image workflow.
ARG GIT_SHA=""
ENV GIT_SHA=$GIT_SHA
COPY pyproject.toml ./
COPY app ./app
RUN pip install .
COPY alembic.ini ./
COPY migrations ./migrations
COPY render-start.sh ./
RUN useradd --system --uid 10001 --home /srv app && mkdir -p /data/media && chown -R app /data /srv
USER 10001
ENV MSP_MEDIA_DIR=/data/media
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
