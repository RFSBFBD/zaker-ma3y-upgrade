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
# --publish publishes the items this pack ships, and only while their licence and credit line are the pack's own.
# An item an admin edited in the console stays draft and the log names it.
python -m app.library_pack --publish

echo "[start] admin bootstrap"
python -m app.bootstrap_admin || echo "[start] admin bootstrap failed; continuing"

# After the admin exists: the atlas models belong to an admin, and the seed import needs a user to hang assets on.
echo "[start] atlas pack"
python -m app.atlas_pack || echo "[start] atlas pack failed; continuing"

echo "[start] worker"
python -m app.jobs.worker &
worker=$!

echo "[start] api on :$PORT"
# --proxy-headers keeps uvicorn's default of trusting X-Forwarded-For only from 127.0.0.1, so a caller
# who reaches the service directly cannot pick the socket address that per-IP rate limits use. The
# Pages bridge sets X-Forwarded-For from CF-Connecting-IP and MSP_TRUST_PROXY makes the app read it.
uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --proxy-headers &
api=$!

# Both children get the shutdown signal, so the worker finishes its current job instead of being cut.
trap 'kill -TERM "$worker" "$api" 2>/dev/null || true' TERM INT
wait "$api"
