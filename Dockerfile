# FacykeOS container (Linux). One container runs the API (waitress, loopback) and the Streamlit dashboard (port 8501).
#   docker compose up -d --build        (see docs/DOCKER.md)
# Semantic search needs sentence-transformers (PyTorch, ~2 GB). It is optional: build with --build-arg WITH_SEMANTIC=1 to include it.
FROM python:3.12-slim

ARG WITH_SEMANTIC=0
WORKDIR /app
COPY requirements.txt ./
RUN if [ "$WITH_SEMANTIC" = "1" ]; then grep -viE '^(pytest|pytest-cov)' requirements.txt > /tmp/req.txt; \
    else grep -viE '^(pytest|pytest-cov|sentence-transformers)' requirements.txt > /tmp/req.txt; fi \
 && pip install --no-cache-dir -r /tmp/req.txt

COPY . .

COPY --chmod=755 <<'SH' /usr/local/bin/facykeos-run
#!/bin/bash
set -e
needed=ANTHROPIC_API_KEY
[ "${MODEL_PROVIDER:-}" = "vertex-eu" ] && needed=VERTEX_PROJECT_ID
for v in CLAUDEOS_SECRET_KEY $needed; do
  eval "val=\${$v:-}"
  [ -n "$val" ] || { echo "$v is empty: set it in .env (see .env.example)" >&2; exit 1; }
done
mkdir -p "$LOG_PATH" "$CHROMADB_PATH" /app/data/vault-workspaces /app/data/outputs-store
python scripts/migrate.py >/dev/null || { echo "database migration failed" >&2; exit 1; }
# First start only: load the default agents, workflows and namespaces.
if [ ! -f /app/data/.seeded ]; then
  python scripts/seed_agents.py && python scripts/seed_workflows.py && python scripts/seed_namespaces.py && touch /app/data/.seeded
fi
# Optional: create the first admin from env (CLAUDEOS_ADMIN_USER / CLAUDEOS_ADMIN_PASSWORD), once.
if [ -n "${CLAUDEOS_ADMIN_USER:-}" ] && [ -n "${CLAUDEOS_ADMIN_PASSWORD:-}" ] && [ ! -f /app/data/.admin-created ]; then
  python scripts/create_admin.py --username "$CLAUDEOS_ADMIN_USER" --password "$CLAUDEOS_ADMIN_PASSWORD" && touch /app/data/.admin-created
fi
FLASK_HOST=127.0.0.1 FLASK_PORT=5000 python scripts/serve_api.py 5000 &
python -m streamlit run dashboard/app.py --server.port 8501 --server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false &
wait -n
exit 1
SH

# Workspace folders and generated outputs live next to the code; send both into the data volume.
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data \
 && rm -rf /app/vault/workspaces /app/outputs/store \
 && ln -s /app/data/vault-workspaces /app/vault/workspaces && ln -s /app/data/outputs-store /app/outputs/store \
 && chown -R app /app
USER app

ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app SQLITE_PATH=/app/data/claudeos.db CHROMADB_PATH=/app/data/chromadb LOG_PATH=/app/data/logs HF_HUB_OFFLINE=1
EXPOSE 8501
VOLUME ["/app/data"]
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/api/v1/health',timeout=4)"
CMD ["facykeos-run"]
