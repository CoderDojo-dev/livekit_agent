# syntax=docker/dockerfile:1
# Build from the REPO ROOT:  docker build -f apps/agent-worker/Dockerfile -t agent-worker .
#
# LAYER ORDER IS THE POINT OF THIS FILE — same defect, same fix as
# services/knowledge-service/Dockerfile; see the long note there.
#
# No layer here reaches Hugging Face at all any more; see the note above the source copy for
# why the weight download was removed rather than merely re-ordered.
#
#   packages/       -> rebuilds everything below   (rare)
#   pyproject.toml  -> reinstalls dependencies     (rare: a dependency changed)
#   any .py         -> reinstalls the source only  (~10 s)
#
# Keep the application source copy LAST.
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd -m app
COPY packages/ ./packages/
RUN pip install ./packages/domain-core ./packages/persistence ./packages/audit-trail ./packages/pii-shield ./packages/observability-kit ./packages/service-auth ./packages/cache ./packages/object-storage ./packages/notification-client ./packages/integration-adapters

# --- third-party dependencies, from the project metadata ALONE ------------------------------
# A stub package beside a copy of pyproject.toml is enough for pip to resolve and install every
# dependency (livekit-agents and its eleven plugin extras included) with none of this app's
# source present. The stub is then uninstalled, leaving the dependencies behind. The local path
# dependencies are already installed above, so pip treats them as satisfied.
#
# The pins are NOT duplicated here: this layer reads them from the same pyproject.toml the app
# is built from, so the two cannot drift.
COPY apps/agent-worker/pyproject.toml /deps/pyproject.toml
RUN mkdir -p /deps/src/_agent_worker_deps_stub \
 && : > /deps/src/_agent_worker_deps_stub/__init__.py \
 && pip install /deps \
 && pip uninstall -y agent-worker \
 && rm -rf /deps

# --- model weights: nothing is downloaded here ----------------------------------------------
# `python -m livekit.agents download-files` used to run here and it was measured at 538 s,
# stalled on `huggingface.co/livekit/turn-detector/.../model_q8.onnx`. It is gone because the
# thing it spent those minutes fetching IS NEVER LOADED.
#
# `download-files` inspects the INSTALLED PLUGINS, not this application's code, and
# `livekit-agents[...]` in pyproject.toml still lists the `turn-detector` extra. So it dutifully
# pulled the multilingual turn-detector weights — while providers/turn_detection.py is, in full:
#
#     def build_turn_detector():
#         return "stt"
#
# That string selects STT endpointing inside AgentSession. The plugin module is never imported;
# the only reference to it anywhere in src/ is the extra in the dependency list. The build was
# downloading half a gigabyte per cache-cold rebuild for a model with no reader.
#
# Silero VAD, which IS used (providers/vad.py, and server.py pre-warms it), ships its ONNX
# inside the `livekit-plugins-silero` wheel and needs no download — verified by running
# build_vad() in this image with the network disabled.
#
# If model-based turn detection is ever actually wanted, the honest way back is to make
# build_turn_detector() return the model AND restore a download step in the same commit, so the
# fetch and its reader arrive together.
USER app

# --- application source (LAST: everything above must survive a code change) ------------------
USER root
COPY apps/agent-worker/ ./apps/agent-worker/
# scripts/agent_readiness.py walks the real persona graph and probes the services
# behind their tools, so it has to run where those personas import and those
# services are reachable. Same placement as knowledge-service and
# notification-service, which ship scripts/ for the same reason.
COPY scripts/ /app/scripts/
# --no-deps: the dependency layer above already installed them from this same pyproject, so this
# is a pure source install. If a dependency ever changes, that layer is what rebuilds.
RUN pip install --no-deps ./apps/agent-worker

USER app
CMD ["python", "apps/agent-worker/src/server.py", "start"]
