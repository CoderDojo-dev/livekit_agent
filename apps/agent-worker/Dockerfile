# syntax=docker/dockerfile:1
# Build from the REPO ROOT:  docker build -f apps/agent-worker/Dockerfile -t agent-worker .
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd -m app
COPY packages/ ./packages/
RUN pip install ./packages/domain-core ./packages/persistence ./packages/audit-trail ./packages/pii-shield ./packages/observability-kit ./packages/service-auth ./packages/cache ./packages/object-storage ./packages/notification-client ./packages/integration-adapters
COPY apps/agent-worker/ ./apps/agent-worker/
# scripts/agent_readiness.py walks the real persona graph and probes the services
# behind their tools, so it has to run where those personas import and those
# services are reachable. Same placement as knowledge-service and
# notification-service, which ship scripts/ for the same reason.
COPY scripts/ /app/scripts/
RUN pip install ./apps/agent-worker

# Switch to the 'app' user before downloading models so they are stored in
# the app user's home directory (~/.cache) and are accessible at runtime.
USER app
RUN python -m livekit.agents download-files

CMD ["python", "apps/agent-worker/src/server.py", "start"]
