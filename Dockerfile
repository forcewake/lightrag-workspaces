# Build the patched UI from immutable upstream source; no host Bun installation.
FROM oven/bun:1.4.5-slim@sha256:b780593f3e10918cbdaec3d5a08d52224b9198069a65eb47812085c2ec007643 AS frontend
USER root
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY build_frontend.sh frontend.patch ./
RUN bash ./build_frontend.sh /build/webui

# The worker preservation hooks deliberately support this LightRAG release only.
FROM ghcr.io/hkuds/lightrag@sha256:a7c3b98cd3f46a63c339d186b52d2048661b5de0c1297637b414119633d6248c AS runtime
ARG VERSION=0.4.0
ARG REVISION=development
LABEL org.opencontainers.image.source="https://github.com/forcewake/lightrag-workspaces" \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.revision=$REVISION \
      org.opencontainers.image.licenses="MIT"
COPY gateway.py worker.py postgres_backend.py postgres_startup.py postgres_inventory.py workspace_management.py migrate_postgres.py /opt/lightrag-multiworkspace/
COPY scripts/init_workspace.py scripts/lightrag_client.py scripts/lightrag_batch.py scripts/lightrag_check.py scripts/workspace_ops.py /opt/lightrag-multiworkspace/scripts/
COPY LICENSE THIRD_PARTY_NOTICES.md /opt/lightrag-multiworkspace/
COPY --from=frontend /build/webui/ /opt/lightrag-multiworkspace/webui/
ENV PYTHONPATH=/opt/lightrag-multiworkspace:/app \
    LIGHTRAG_MULTIWORKSPACE_STATIC=/opt/lightrag-multiworkspace/webui \
    LIGHTRAG_MULTIWORKSPACE_RUNTIME=/app/data/workspace-runtime
WORKDIR /app
EXPOSE 9621
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9621/livez', timeout=5).close()"]
ENTRYPOINT ["python", "-m", "uvicorn", "gateway:app", "--host", "0.0.0.0", "--port", "9621", "--workers", "1"]
CMD []
