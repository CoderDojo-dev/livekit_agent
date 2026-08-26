"""knowledge-service entrypoint (Blueprint section 4.4 / 7.6): RAG search over the corpus.

`/health` is a real readiness probe, not a liveness lie: it proves the embedding model loads and
emits the configured width, and that the Qdrant collection exists with a matching dimension and
distance. If either is wrong the service reports 503 rather than answering callers from an index
it cannot actually search (RAG phase 2).

`/search` is dense-only (RAG phase 4). When the index is unusable it returns 503 instead of
quietly serving term-overlap results that look like RAG but are not.
"""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, Form, HTTPException, Response, UploadFile, status
from fastapi import File as FastAPIFile
from fastapi.concurrency import run_in_threadpool

from knowledge_service.embeddings import EmbeddingError, get_embedder
from knowledge_service.qdrant_store import QdrantError, qdrant_collection, verify_collection
from knowledge_service.retriever import RetrieverUnavailable, get_retriever
from knowledge_service.schemas import (
    DocumentListResponse,
    DocumentSummary,
    PassageModel,
    PurgeResponse,
    SearchRequest,
    SearchResponse,
    UploadResponse,
)
from observability_kit import configure_tracer, instrument_app
from service_auth import require_internal_key

logger = logging.getLogger(__name__)

# THIS SERVICE HAD NO VOICE.
#
# Uvicorn configures its own loggers and leaves the root at WARNING with no handler, so
# every INFO this module emits went nowhere: "embedding model warm and validated",
# "dense retriever ready", "retriever warm-up search done" — none of them have ever
# appeared in `docker logs`. That is not a cosmetic gap. The warm-up below used to run a
# query that cleared no relevance gate and therefore warmed almost nothing, and the one
# thing that would have revealed it is the line saying how many passages it got back.
# A diagnostic nobody can read is not a diagnostic.
#
# Guarded so a deployment that configures logging properly (a JSON formatter, a log
# shipper) keeps its own setup: this only fills in the gap when nothing else has.
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO)

_UPLOAD_FILE = FastAPIFile(...)

# The query the warm-up runs. It must be one that survives every relevance gate, because
# a query that returns nothing skips the cross-encoder and warms almost none of the path
# a caller actually pays for — see the note at the warm-up call site. Overridable so a
# re-ingested corpus can be given a query that still matches it; the logs say plainly
# when the configured one has stopped returning passages.
DEFAULT_WARM_QUERY = "quelles sont les offres disponibles"

# How often to re-run it. Zero disables the loop.
#
# WHY A PERIODIC WARM-UP IS NOT BELT-AND-BRACES. Warming once at boot only helps the
# first caller of the container's life. Measured here: a search that costs ~0.8 s when
# the service has been busy took 3.5 s on the first request after the container had been
# idle for two hours, and 5.8 s in another run — over the 7 s tool budget once the MCP
# and agent hops are added, which is exactly how a caller gets told "je ne peux pas
# accéder à ces informations" for a question the knowledge base answers correctly thirty
# seconds later. The cost of preventing that is one search every two minutes: ~0.7 s of
# CPU per interval, a 0.6% duty cycle, and it makes the first caller's experience the
# same as the hundredth's.
#
# Note the container health probe does NOT do this job. /health embeds a short string,
# which keeps the 6 ms dense path warm and never touches the ~700 ms cross-encoder, so
# the expensive half went cold between calls no matter how healthy the probe reported.
DEFAULT_KEEP_WARM_S = 120.0


def warm_query() -> str:
    return os.getenv("KNOWLEDGE_WARM_QUERY", DEFAULT_WARM_QUERY)


def keep_warm_interval_s() -> float:
    """Seconds between keep-warm searches; 0 (or an unusable value) disables the loop."""
    raw = os.getenv("KNOWLEDGE_KEEP_WARM_S")
    if raw is None:
        return DEFAULT_KEEP_WARM_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("KNOWLEDGE_KEEP_WARM_S=%r is not a number; using %.0fs", raw, DEFAULT_KEEP_WARM_S)
        return DEFAULT_KEEP_WARM_S


def _warm_search(reason: str) -> None:
    """Run one real search to keep every stage resident. Never raises.

    Reports the passage count rather than just "done": a warm-up that returns nothing is
    not a warm-up, and that failure is silent by nature — the service stays healthy, the
    search path stays correct, and only the latency of the first real question gives it
    away. Saying so in the log is what makes it diagnosable.
    """
    query = warm_query()
    try:
        passages = get_retriever().search(query, top_k=1)
    except Exception as exc:
        logger.warning("retriever warm-up search failed (%s): %s", reason, exc)
        return
    if passages:
        logger.info("retriever warm-up search done (%s, %d passage(s))", reason, len(passages))
    else:
        logger.warning(
            "retriever warm-up query %r returned NO passages: it is not reaching the "
            "relevance gate, so the cross-encoder stays cold and the first real question "
            "will pay for it. Set KNOWLEDGE_WARM_QUERY to something this corpus answers.",
            query,
        )


async def _warm_loop() -> None:
    """Warm once at boot, then keep warming on an interval. Never raises.

    EVERY SEARCH HERE RUNS IN A WORKER THREAD, including the boot one, and that is what
    keeps the lifespan non-blocking. The CE gate loads on a background thread just above
    and holds a lock while it does; a warm-up search touches that same lock, so running
    it inline would have made the lifespan wait for the model load — reintroducing
    exactly the startup stall the background thread was added to avoid, and holding
    /health down with it on any deployment where the weights still have to be fetched.

    The interval search runs in a thread for the second reason /search does: it is ~0.7 s
    of CPU, and parking the event loop for that would make the keep-warm a source of the
    latency it exists to prevent.
    """
    try:
        await run_in_threadpool(_warm_search, "boot")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("boot warm-up skipped: %s", exc)

    interval = keep_warm_interval_s()
    if interval <= 0:
        logger.info("keep-warm loop disabled (KNOWLEDGE_KEEP_WARM_S=0); warmed once at boot")
        return
    logger.info("keep-warm loop every %.0fs", interval)
    while True:
        await asyncio.sleep(interval)
        try:
            await run_in_threadpool(_warm_search, "keep-warm")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a warm-up must never be able to stop itself
            logger.debug("keep-warm iteration skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Warm the ONNX session and the retriever at boot.

    The first caller question should not pay the model-load cost, and a broken index should be
    visible in the logs at startup. Failures are logged, not raised: the container stays up and
    reports 503 on /health and /search, which is easier to diagnose than a crash-loop.
    """
    try:
        get_embedder().health_check()
        logger.info("embedding model warm and validated")
    except EmbeddingError as exc:
        logger.error("embedding model failed to warm up: %s", exc)
    try:
        get_retriever()
        logger.info("dense retriever ready")
    except RetrieverUnavailable as exc:
        logger.error("retriever unavailable: %s", exc)
    try:
        from knowledge_service.embeddings import get_sparse_embedder, hybrid_enabled

        if hybrid_enabled():
            get_sparse_embedder().health_check()
            logger.info("sparse BM25 embedder warm")
    except Exception as exc:
        logger.error("sparse embedder failed to warm up: %s", exc)
    # Cross-encoder reranker (Phase 7, retired from realtime path in Phase 8). Default OFF:
    # kept for offline eval; not on the readiness path. The hybrid dense+BM25+RRF is the gate.
    from knowledge_service.reranker import RerankError, get_reranker, reranker_enabled

    if reranker_enabled():
        try:
            get_reranker().health_check()  # ~1.1 GB if enabled
            logger.info("reranker warm and validated")
        except RerankError as exc:
            logger.error("reranker failed to warm up: %s", exc)
    # Small cross-encoder gate (Phase 8.1, ~118 MB). Degradable: failure is logged,
    # not raised — the dense+sparse path passes through unchanged. Warms in a background
    # thread so a slow HuggingFace download does NOT block the lifespan (and /health).
    import threading

    from knowledge_service.ce_gate import CEGateError, ce_gate_enabled, get_ce_gate

    if ce_gate_enabled():
        def _warm_ce_gate():
            try:
                get_ce_gate().health_check()
                logger.info("CE gate warm and validated")
            except CEGateError as exc:
                logger.warning("CE gate failed to warm: %s", exc)
        threading.Thread(target=_warm_ce_gate, daemon=True).start()
    # Warm-up: run one real search so the first caller question does not pay the
    # retrieval-path cost (Qdrant connection, filter build, RRF fusion, CE gate).
    #
    # THE OLD WARM-UP QUERY WARMED THE CHEAP HALF ONLY. It searched for "forfait",
    # which is measurably the wrong query for the job: on this corpus it clears no
    # relevance gate, so `search` returns [] after the dense stage and NEVER REACHES
    # the cross-encoder. Measured side by side in this container:
    #
    #     "forfait"                             6.5 ms   0 passages   CE gate skipped
    #     "quelles sont les offres disponibles"  639 ms   1 passage    CE gate ran
    #
    # 6.5 ms against 639 ms is the whole story of the "first RAG question is slow and
    # comes back with no answer" report: dense+BM25 is essentially free and the CE gate
    # is essentially all of the cost, and the one thing the warm-up existed to prepare
    # was the one thing it never touched. A query that returns nothing exercises nothing.
    warm = asyncio.create_task(_warm_loop())
    try:
        yield
    finally:
        warm.cancel()
        with suppress(asyncio.CancelledError):
            await warm


app = FastAPI(
    title="knowledge-service",
    dependencies=[Depends(require_internal_key)],
    lifespan=lifespan,
)

# Correlation id on every request and log line, Prometheus metrics on /metrics, and OTel
# tracing when an OTLP endpoint is configured. One call; each layer degrades to a
# pass-through when its dependency is absent.
configure_tracer("knowledge-service")
instrument_app(app, "knowledge-service")


@app.get("/health")
def health(response: Response) -> dict:
    """Readiness: the embedding model, the collection, and the retriever must all be usable."""
    checks: dict[str, str] = {}
    embedder = get_embedder()

    try:
        embedder.health_check()
        checks["embedder"] = "ok"
    except EmbeddingError as exc:
        checks["embedder"] = f"error: {exc}"

    points: int | None = None
    try:
        report = verify_collection()
        points = report["points"]
        checks["qdrant_collection"] = "ok"
    except QdrantError as exc:
        checks["qdrant_collection"] = f"error: {exc}"

    try:
        get_retriever()
        checks["retriever"] = "ok"
    except RetrieverUnavailable as exc:
        checks["retriever"] = f"error: {exc}"

    # Sparse BM25 embedder (Phase 8 hybrid). Tiny model, quick check.
    from knowledge_service.embeddings import get_sparse_embedder, hybrid_enabled

    if hybrid_enabled():
        try:
            get_sparse_embedder().health_check()
            checks["sparse_embedder"] = "ok"
        except Exception as exc:
            checks["sparse_embedder"] = f"error: {exc}"

    # Small CE gate (Phase 8.1). OUTSIDE the readiness gate: error does NOT cause 503.
    # Does NOT trigger a download — just reports the current state so /health stays fast.
    from knowledge_service.ce_gate import ce_gate_enabled, get_ce_gate

    if ce_gate_enabled():
        gate = get_ce_gate()
        if gate._model is not None:
            checks["ce_gate"] = "ok"
        else:
            checks["ce_gate"] = "warming"
    else:
        checks["ce_gate"] = "disabled"

    ready = all(v == "ok" for k, v in checks.items() if k != "ce_gate")
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ok" if ready else "degraded",
        "model": embedder.model_name,
        "dimensions": embedder.dimensions,
        "collection": qdrant_collection(),
        "points": points,
        "checks": checks,
    }


@app.post("/search", response_model=SearchResponse)
async def search(req: SearchRequest) -> SearchResponse:
    """Return ranked, source-attributed passages for a query. 503 when the index is unusable.

    RETRIEVAL RUNS IN A WORKER THREAD, and that is not a micro-optimisation.

    `Retriever.search` is synchronous CPU work: a fastembed ONNX pass, two Qdrant
    round-trips, and a torch cross-encoder gate over the survivors. Measured on this
    corpus the cheap stages are ~6 ms and the gate is ~700 ms — so calling it inline
    from `async def` parked the ENTIRE event loop for two thirds of a second per query.

    Nothing else could run in that window: not a second caller's search, not the
    container health probe, not even reading the next request off the socket. Two
    callers asking at once did not take 700 ms each, they took 700 ms and 1.4 s, and a
    third was already inside the agent's 7 s tool budget with the service perfectly
    healthy. `upload_document` and the two lifecycle routes below already understood
    this; the one route on the voice path did not.
    """
    def _search():
        return get_retriever().search(
            req.query, top_k=req.top_k, filters=req.filters(), min_score=req.min_score
        )

    try:
        passages = await run_in_threadpool(_search)
    except RetrieverUnavailable as exc:
        # Never fall back to term overlap: a plausible wrong answer is worse than a clear failure.
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return SearchResponse(
        passages=[
            PassageModel(
                text=p.text, source=p.source, score=p.score, title=p.title,
                language=p.language, document_type=p.document_type,
                version=p.version, metadata=p.metadata,
            )
            for p in passages
        ]
    )


@app.post("/knowledge/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = _UPLOAD_FILE,
    document_type: str = Form("general"),
    auto_ingest: bool = Form(True),
) -> UploadResponse:
    """Store a document in the knowledge bucket and index it immediately.

    `document_type` becomes the bucket folder and the retrievable taxonomy, so an operator can
    add a PDF/DOCX/CSV/JSON/Markdown file and have it searchable when the call returns - without
    the two manual CLI steps that previously blocked iterative testing.

    Ingestion runs in a worker thread: parsing and embedding are CPU-bound and would otherwise
    stall the event loop serving live `/search` traffic.
    """
    from knowledge_service.ingestion import store_and_ingest

    raw = await file.read()
    try:
        result = await run_in_threadpool(
            store_and_ingest, raw, file.filename or "", document_type, auto_ingest
        )
    except ValueError as exc:  # rejected input: unsupported format, empty, too large
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:  # storage/pipeline problem: surfaced, never a silent no-op
        logger.exception("upload failed for %s", file.filename)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if result["status"] == "failed":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=result["message"])
    return UploadResponse(**result)


@app.get("/knowledge/documents", response_model=DocumentListResponse)
async def list_knowledge_documents() -> DocumentListResponse:
    """Inventory of the corpus: what is indexed, in what version, with how many live chunks.

    Without this an operator cannot see what the agent will answer from - and cannot spot that a
    stray upload is outranking real procedures.
    """
    from knowledge_service.lifecycle import list_documents
    from persistence.engine import session_scope

    def _read() -> list[dict]:
        with session_scope() as session:
            return list_documents(session)

    rows = await run_in_threadpool(_read)
    documents = [DocumentSummary(**row) for row in rows]
    return DocumentListResponse(
        documents=documents,
        total_documents=len(documents),
        total_chunks=sum(document.chunks for document in documents),
    )


@app.delete("/knowledge/documents/{source:path}", response_model=PurgeResponse)
async def purge_knowledge_document(source: str, remove_object: bool = True) -> PurgeResponse:
    """Remove a document from the index, the records, and the bucket.

    `source` is the bucket key (e.g. `tests/env_config.txt`), so it contains slashes - hence the
    `:path` converter. The object is deleted by default: an archived document no longer matches
    the checksum guard, so a file left in the bucket would be re-ingested on the next scan.
    """
    from knowledge_service.lifecycle import purge_document
    from knowledge_service.retriever import reset_retriever
    from persistence.engine import session_scope

    def _purge() -> dict:
        with session_scope() as session:
            return purge_document(session, source, remove_object=remove_object)

    try:
        result = await run_in_threadpool(_purge)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("purge failed for %s", source)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    reset_retriever()  # the index shrank; drop any memo (it may now be empty)
    return PurgeResponse(**result)


def run() -> None:
    """Console-script entrypoint: `knowledge-service` (see [project.scripts]). Serves on :8102."""
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8102)
