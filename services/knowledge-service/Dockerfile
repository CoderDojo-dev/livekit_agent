# syntax=docker/dockerfile:1
# Build from the REPO ROOT:  docker build -f services/knowledge-service/Dockerfile -t knowledge-service .
#
# LAYER ORDER IS THE POINT OF THIS FILE.
#
# Dependencies are installed from pyproject.toml ALONE, before any source is copied, so an
# ordinary code change reinstalls one small package instead of re-resolving the whole tree.
# No layer reaches the network for model weights; see the note further down for why.
#
# WHAT INVALIDATES WHAT:
#
#   packages/           -> rebuilds everything below     (rare)
#   pyproject.toml      -> reinstalls dependencies      (rare: a dependency changed)
#   any .py             -> reinstalls the source only    (~10 s)
#
# Keep the application source copy LAST: moving it above the dependency install puts the
# whole dependency resolution behind every one-line code change again.
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Where the model cache lives. compose mounts the named volume `knowledge-models` here, so the
# weights are fetched once per machine and reused by every image built afterwards.
ENV EMBEDDING_MODEL=intfloat/multilingual-e5-small \
    EMBEDDING_DIMENSIONS=384 \
    EMBEDDING_CACHE_DIR=/opt/models \
    HF_HOME=/opt/models
WORKDIR /app
RUN useradd -m app
COPY packages/ ./packages/
RUN pip install ./packages/domain-core ./packages/persistence ./packages/audit-trail ./packages/pii-shield ./packages/observability-kit ./packages/service-auth ./packages/cache ./packages/object-storage ./packages/notification-client ./packages/integration-adapters
# Install torch CPU-only BEFORE sentence-transformers so pip resolves the dep to the
# light (~118 MB) CPU wheel instead of pulling ~2 GB of CUDA libs.
RUN pip install --no-cache-dir torch==2.2.2 --index-url https://download.pytorch.org/whl/cpu

# --- third-party dependencies, from the project metadata ALONE ------------------------------
# A stub package next to a copy of pyproject.toml is enough for pip to resolve and install
# every dependency this service declares, without any of its source being present. The stub is
# then uninstalled, leaving the dependencies behind. The local path dependencies
# (observability-kit, service-auth, domain-core, persistence, object-storage) are already
# installed above, so pip treats them as satisfied and never reaches for PyPI.
#
# The pins are NOT duplicated here on purpose: this layer reads them from the same
# pyproject.toml the service is built from, so the two can never drift.
COPY services/knowledge-service/pyproject.toml /deps/pyproject.toml
RUN mkdir -p /deps/src/knowledge_service \
 && : > /deps/src/knowledge_service/__init__.py \
 && pip install /deps \
 && pip uninstall -y knowledge-service \
 && rm -rf /deps
# Force numpy<2: torch 2.2.2 CPU was compiled against numpy 1.x ABI; numpy 2.x breaks it.
RUN pip install --no-cache-dir "numpy>=1.26,<2" --no-deps

# --- model weights: NOT downloaded here, on purpose -----------------------------------------
# There used to be a layer here that fetched ~1.4 GB of weights from Hugging Face (dense E5,
# sparse BM25 and the cross-encoder gate) so a started container never had to. It is gone
# because it could not work, and that is worth writing down so nobody re-adds it.
#
# compose mounts the named volume `knowledge-models` at /opt/models, and A VOLUME MOUNT SHADOWS
# THE IMAGE DIRECTORY UNDER IT. Docker seeds an EMPTY named volume from the image once; after
# that the image's copy is unreachable. So on any machine that has run this service before, the
# baked gigabyte was downloaded during the build and then never read again -- while
# `make rebuild` ends in `docker builder prune -f`, which discards the build cache, so the next
# rebuild downloaded the whole gigabyte over again. Two rebuilds in a row were cancelled at 13
# and 28 minutes with the step still reading "Fetching 5 files: 80%". The retry loop could not
# help: it retried on FAILURE, and a slow download is not a failure, so a stalled fetch simply
# ran until somebody pressed Ctrl-C.
#
# The volume is the real cache, and a better one than the image was:
#   - fetched ONCE PER MACHINE instead of once per cache-cold build;
#   - survives `builder prune`, `--no-cache`, image rebuilds and `down`;
#   - resumable, because a half-fetched blob is still there for the next attempt.
#
# So this build reaches the network for nothing and cannot hang on it. On a fresh machine the
# weights are fetched by the FIRST container start: the lifespan in main.py blocks on the dense
# model before reporting ready, with the cross-encoder loading on a background thread behind it.
# The healthcheck start-period is sized for that first fetch.
RUN mkdir -p /opt/models && chown -R app:app /opt/models

# --- application source (LAST: everything above must survive a code change) ------------------
COPY services/knowledge-service/ ./services/knowledge-service/
COPY scripts/ /app/scripts/
# --no-deps: the dependency layer above already installed them from this same pyproject, so
# this is a pure source install. If a dependency ever changes, that layer is what rebuilds.
RUN pip install --no-deps ./services/knowledge-service

USER app
EXPOSE 8102
# start-period has to cover the WORST first start, not the usual one. With a warm
# `knowledge-models` volume the embedder is a file read plus its ONNX warm-up (~30 s). With an
# EMPTY volume -- a fresh machine, or after `docker volume rm` -- the same start also fetches
# ~935 MB from Hugging Face first. A 30 s window failed that case and reported the service
# unhealthy while it was doing exactly what it should, which blocks every `depends_on` behind
# it. Probes that fail inside the start period do not count against `retries`, so a wide window
# costs a warm start nothing and is the difference between a slow first boot and a broken one.
HEALTHCHECK --interval=15s --timeout=10s --retries=5 --start-period=900s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8102/health')" || exit 1
CMD ["uvicorn", "knowledge_service.main:app", "--host", "0.0.0.0", "--port", "8102"]
