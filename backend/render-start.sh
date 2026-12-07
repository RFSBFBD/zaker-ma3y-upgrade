#!/bin/sh
# Start command for a host that gives one container (Render Free: one web service, no pre-deploy
# command, no persistent disk, no second service for the worker). Order matters:
#   1. migrations, 2. built-in library pack (idempotent), 3. first admin only,
#   4. the worker and the API together so both see /data/media.
set -e

: "${PORT:=8000}"

echo "[start] alembic upgrade head"
alembic upgrade head

echo "[start] library pack"
python -m app.library_pack

echo "[start] admin bootstrap"
python -m app.bootstrap_admin || echo "[start] admin bootstrap failed; continuing"

echo "[start] worker"
python -m app.jobs.worker &
worker=$!

echo "[start] api on :$PORT"
uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips='*' &
api=$!

# Both children get the shutdown signal, so the worker finishes its current job instead of being cut.
trap 'kill -TERM "$worker" "$api" 2>/dev/null || true' TERM INT
wait "$api"
