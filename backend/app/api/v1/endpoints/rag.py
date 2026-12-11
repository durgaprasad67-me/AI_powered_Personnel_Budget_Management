from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.deps import (
    get_analytics_service,
    get_current_user_id,
    get_insight_service,
    get_rag_document_repository,
)
from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.rag_cache import (
    get_cached_answer,
    get_redis_client,
    get_semantic_cached_answer,
    get_user_data_version,
    invalidate_user_cache,
    normalize_question,
    set_cached_answer,
)
from app.integrations.gemini_key_pool import AllKeysExhausted
from app.integrations.llm import LLMNotConfiguredError, get_embedding_model
from app.integrations.vector_store import (
    delete_document,
    document_vectors_are_current,
    mark_document_vectors_stale,
)
from app.repositories.rag_documents import RAGDocumentRepository
from app.schemas.insights import SpendingInsightRequest
from app.schemas.rag import (
    DocumentIndexResponse,
    RAGAnswerResponse,
    RAGDocumentSummary,
    RAGQuestionRequest,
)
from app.services.analytics import AnalyticsService
from app.services.insights import InsightService
from app.services.rag.answering import answer_with_rag
from app.services.rag.documents import (
    MAX_DOCUMENT_SIZE,
    SUPPORTED_EXTENSIONS,
    content_hash,
    index_parsed_document,
    normalize_filename,
    prepare_document,
    stable_document_id,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai/rag", tags=["AI RAG"])


@router.get(
    "/documents",
    response_model=list[RAGDocumentSummary],
)
async def get_rag_documents(
    user_id: str = Depends(get_current_user_id),
    repository: RAGDocumentRepository = Depends(get_rag_document_repository),
):
    documents = await repository.list_for_user(user_id)
    return [
        {
            "doc_id": str(document.get("doc_id") or document.get("document_id") or ""),
            "source": str(
                document.get("source")
                or document.get("original_filename")
                or "Knowledge base"
            ),
            "chunk_count": int(
                document.get("chunk_count") or document.get("chunks_created") or 0
            ),
            "vector_index_status": str(
                document.get("status")
                or document.get("vector_index_status")
                or "pending"
            ),
        }
        for document in documents
    ]


@router.delete(
    "/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_rag_document(
    doc_id: str,
    user_id: str = Depends(get_current_user_id),
    repository: RAGDocumentRepository = Depends(get_rag_document_repository),
):
    if not doc_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document ID cannot be empty.",
        )

    source = await repository.get(user_id=user_id, doc_id=doc_id)
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RAG document not found.",
        )

    try:
        await run_in_threadpool(delete_document, doc_id, user_id)
        if not await repository.delete(user_id=user_id, doc_id=doc_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="RAG document not found.",
            )
        await invalidate_user_cache(user_id)
    except HTTPException:
        raise
    except AllKeysExhausted:
        raise
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc
    except Exception as exc:
        logger.warning(
            "Failed to delete RAG document",
            extra={"error_type": type(exc).__name__},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to delete the indexed document.",
        ) from exc

    return None


@router.post(
    "/documents",
    response_model=DocumentIndexResponse,
    status_code=status.HTTP_201_CREATED,
)
async def index_knowledge_document(
    file: Annotated[UploadFile, File(...)],
    user_id: str = Depends(get_current_user_id),
    repository: RAGDocumentRepository = Depends(get_rag_document_repository),
):
    raw_filename = file.filename or ""
    filename = Path(raw_filename.replace("\\", "/")).name
    extension = Path(filename).suffix.lower()
    if not filename or filename in {".", ".."} or extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                "Unsupported file type. Supported types: "
                f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            ),
        )

    try:
        content = await file.read(MAX_DOCUMENT_SIZE + 1)
        if len(content) > MAX_DOCUMENT_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Document exceeds the maximum allowed size of 10 MB.",
            )
        if not content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded document is empty.",
            )

        chunks = await run_in_threadpool(prepare_document, filename, content)
        if not chunks:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="No text or table rows were found in the document.",
            )

        uploaded_at = datetime.now(timezone.utc).isoformat()
        document_hash = content_hash(content)
        doc_id = stable_document_id(filename)
        normalized = normalize_filename(filename)

        # Duplicate prevention: check if identical document is already indexed and current
        existing_doc = await repository.get(user_id=user_id, doc_id=doc_id)
        if (
            existing_doc is not None
            and existing_doc.get("content_hash") == document_hash
            and (
                existing_doc.get("status") == "completed"
                or existing_doc.get("vector_index_status") == "completed"
            )
        ):
            is_current = await run_in_threadpool(
                document_vectors_are_current, doc_id, user_id, document_hash
            )
            if is_current:
                chunk_count = int(
                    existing_doc.get("chunk_count")
                    or existing_doc.get("chunks_created")
                    or 0
                )
                return DocumentIndexResponse(
                    doc_id=doc_id,
                    filename=filename,
                    chunks_created=chunk_count,
                    message="Document is already indexed and up-to-date in ChromaDB.",
                )

        collection_name = get_settings().chroma_collection_name
        await repository.upsert_source(
            {
                "user_id": user_id,
                "doc_id": doc_id,
                "document_id": doc_id,
                "normalized_filename": normalized,
                "source": filename,
                "original_filename": filename,
                "file_type": extension.lstrip("."),
                "raw_content": content,
                "content_hash": document_hash,
                "uploaded_at": uploaded_at,
                "status": "processing",
                "vector_index_status": "processing",
                "embedding_model": get_settings().gemini_embedding_model,
                "collection_name": collection_name,
                "chroma_collection": collection_name,
                "chunks_created": 0,
                "chunk_count": 0,
            }
        )

        try:
            await run_in_threadpool(mark_document_vectors_stale, doc_id, user_id)

            result = await run_in_threadpool(
                index_parsed_document,
                chunks,
                user_id=user_id,
                source_filename=filename,
                doc_id=doc_id,
                content_hash_value=document_hash,
                uploaded_at=uploaded_at,
            )
            chunks_created = int(result["chunks_created"])
            await repository.mark_indexed(
                user_id=user_id,
                doc_id=doc_id,
                content_hash=document_hash,
                indexed_at=datetime.now(timezone.utc).isoformat(),
                embedding_model=get_settings().gemini_embedding_model,
                chunks_created=chunks_created,
                collection_name=collection_name,
            )
            await invalidate_user_cache(user_id)
            return DocumentIndexResponse(
                doc_id=doc_id,
                filename=filename,
                chunks_created=chunks_created,
                message="Document indexed successfully in ChromaDB.",
            )
        except Exception as exc:
            logger.warning(
                "Document indexing failed for doc_id=%s: %s", doc_id, exc, exc_info=True
            )
            try:
                await run_in_threadpool(delete_document, doc_id, user_id)
            except Exception as clean_exc:
                logger.warning("Cleanup of partial vectors failed: %s", clean_exc)
            await repository.mark_failed(
                user_id=user_id,
                doc_id=doc_id,
                error_message=str(exc),
            )
            raise

    except HTTPException:
        raise
    except AllKeysExhausted:
        raise
    except LLMNotConfiguredError as exc:
        logger.warning("Gemini configuration is missing for RAG document indexing")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.warning(
            "Failed to index uploaded RAG document",
            extra={"error_type": type(exc).__name__},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Document indexing failed. Check embedding configuration.",
        ) from exc
    finally:
        await file.close()


_NON_CACHEABLE_ANSWER_PREFIXES = (
    "i don't know",
    "i couldn't find information",
    "unable to retrieve information",
    "please provide a question",
    "please include a month or year",
    "⚠️ warning: access denied",
    "access denied",
)

_NON_CACHEABLE_ANSWER_SUBSTRINGS = (
    "i don't know",
    "i do not know",
    "couldn't find",
    "could not find",
    "don't have enough information",
    "do not have enough information",
    "no matching",
    "no data available",
    "no transaction data found",
    "no transactions were found",
    "no transactions recorded",
    "no transaction was found",
    "unable to find",
    "not enough information",
    "cannot answer",
    "can't answer",
)

_inflight_locks: dict[tuple[int, str], tuple[asyncio.Lock, int]] = {}


def _user_log_ref(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:16]


@asynccontextmanager
async def _singleflight_lock(lock_key: str):
    loop_key = (id(asyncio.get_running_loop()), lock_key)
    entry = _inflight_locks.get(loop_key)
    if entry is None:
        lock = asyncio.Lock()
        _inflight_locks[loop_key] = (lock, 1)
    else:
        lock, ref_count = entry
        _inflight_locks[loop_key] = (lock, ref_count + 1)
    try:
        async with lock:
            yield
    finally:
        current = _inflight_locks.get(loop_key)
        if current is not None:
            cur_lock, cur_count = current
            if cur_count <= 1:
                _inflight_locks.pop(loop_key, None)
            else:
                _inflight_locks[loop_key] = (cur_lock, cur_count - 1)


def _is_cacheable_rag_result(result: dict) -> bool:
    answer = str(result.get("answer") or "").strip()
    if not answer:
        return False
    lowered = answer.casefold()
    if any(lowered.startswith(prefix) for prefix in _NON_CACHEABLE_ANSWER_PREFIXES):
        return False
    if any(phrase in lowered for phrase in _NON_CACHEABLE_ANSWER_SUBSTRINGS):
        return False
    return True


def _build_cached_response(
    question: str, cached_payload: dict, user_ref: str
) -> RAGAnswerResponse:
    logger.info('{"event":"rag_cache_hit","user_ref":"%s"}', user_ref)
    return RAGAnswerResponse.model_validate(
        {
            "question": question,
            "answer": cached_payload["answer"],
            "sources": cached_payload.get("sources", []),
            "source_chunks": cached_payload.get("source_chunks", []),
            "key_findings": cached_payload.get("key_findings", []),
            "recommendations": cached_payload.get("recommendations", []),
            "limitations": cached_payload.get("limitations", []),
            "cached": True,
        }
    )


async def _embed_question(question: str) -> list[float] | None:
    """Compute a query embedding for Tier-2 semantic caching, failing open as None."""
    if not get_settings().redis_enabled and get_redis_client() is None:
        return None
    try:
        model = get_embedding_model()
        if hasattr(model, "aembed_semantic"):
            vec = await model.aembed_semantic(question)
        else:
            vec = await model.aembed_query(question)
        return [float(x) for x in vec] if vec else None
    except Exception as exc:
        logger.debug("Semantic cache embedding skipped (%s).", type(exc).__name__)
        return None


@router.post(
    "/ask",
    response_model=RAGAnswerResponse,
)
async def ask_knowledge_base(
    request: RAGQuestionRequest,
    user_id: str = Depends(get_current_user_id),
    analytics: AnalyticsService = Depends(get_analytics_service),
    insight_service: InsightService = Depends(get_insight_service),
):
    question = request.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    is_insights_mode = request.mode == "insights"
    if is_insights_mode:
        quick = insight_service.quick_reply(question)
        if quick is not None:
            reply_text, suggestions = quick
            return RAGAnswerResponse(
                question=question,
                answer=reply_text,
                suggestions=suggestions,
                cached=False,
            )

    cache_mode = "insights" if is_insights_mode else None
    cache_rec = request.include_recommendations if is_insights_mode else None
    cacheable_scope = len(request.history) == 0
    cache_k = None if request.k == 6 else request.k
    user_ref = _user_log_ref(user_id)

    if cacheable_scope:
        cached_payload = await get_cached_answer(
            user_id,
            question,
            k=cache_k,
            source_type=request.source_type,
            start_date=request.start_date,
            end_date=request.end_date,
            mode=cache_mode,
            include_recommendations=cache_rec,
        )
        if cached_payload is not None:
            return _build_cached_response(question, cached_payload, user_ref)

    async def _compute_and_store() -> RAGAnswerResponse:
        query_vector: list[float] | None = None
        if cacheable_scope:
            rechecked = await get_cached_answer(
                user_id,
                question,
                k=cache_k,
                source_type=request.source_type,
                start_date=request.start_date,
                end_date=request.end_date,
                mode=cache_mode,
                include_recommendations=cache_rec,
            )
            if rechecked is not None:
                return _build_cached_response(question, rechecked, user_ref)

            query_vector = await _embed_question(question)
            if query_vector:
                semantic_match = await get_semantic_cached_answer(
                    user_id,
                    question,
                    query_vector,
                    k=cache_k,
                    source_type=request.source_type,
                    start_date=request.start_date,
                    end_date=request.end_date,
                    mode=cache_mode,
                    include_recommendations=cache_rec,
                )
                if semantic_match is not None:
                    matched_payload, sim_score = semantic_match
                    logger.info(
                        '{"event":"rag_semantic_cache_hit","user_ref":"%s","score":%.4f}',
                        user_ref,
                        sim_score,
                    )
                    return _build_cached_response(question, matched_payload, user_ref)

            logger.info('{"event":"rag_cache_miss","user_ref":"%s"}', user_ref)

        data_version = await get_user_data_version(user_id) if cacheable_scope else None

        if is_insights_mode:
            insight_resp = await insight_service.spending_insights(
                SpendingInsightRequest(
                    question=question,
                    start_date=request.start_date,
                    end_date=request.end_date,
                    include_recommendations=request.include_recommendations,
                ),
                user_id=user_id,
                rag_fn=answer_with_rag,
            )
            result = {
                "question": question,
                "answer": insight_resp.summary,
                "sources": [],
                "source_chunks": [],
                "key_findings": list(insight_resp.key_findings),
                "recommendations": [
                    item.model_dump(mode="json")
                    for item in insight_resp.recommendations
                ],
                "limitations": list(insight_resp.limitations),
            }
        else:
            result = await answer_with_rag(
                question=question,
                k=request.k,
                user_id=user_id,
                analytics=analytics,
                history=[item.model_dump() for item in request.history],
                source_type=request.source_type,
                start_date=request.start_date,
                end_date=request.end_date,
            )

        if cacheable_scope and _is_cacheable_rag_result(result):
            await set_cached_answer(
                user_id,
                question,
                answer=str(result["answer"]),
                sources=list(result.get("sources") or []),
                source_chunks=list(result.get("source_chunks") or []),
                key_findings=list(result.get("key_findings") or []),
                recommendations=list(result.get("recommendations") or []),
                limitations=list(result.get("limitations") or []),
                data_version=data_version,
                k=cache_k,
                source_type=request.source_type,
                start_date=request.start_date,
                end_date=request.end_date,
                mode=cache_mode,
                include_recommendations=cache_rec,
                query_vector=query_vector,
            )
        return RAGAnswerResponse.model_validate({**result, "cached": False})

    try:
        if cacheable_scope:
            sf_key = "|".join(
                [
                    user_id,
                    request.mode,
                    str(cache_rec),
                    normalize_question(question),
                    str(cache_k),
                    str(request.source_type),
                    str(request.start_date),
                    str(request.end_date),
                ]
            )
            async with _singleflight_lock(sf_key):
                return await _compute_and_store()
        return await _compute_and_store()
    except (AllKeysExhausted, ExternalServiceError):
        raise
    except LLMNotConfiguredError as exc:
        logger.warning("Gemini configuration is missing for RAG answering")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.warning(
            "RAG question answering failed",
            extra={"error_type": type(exc).__name__},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to answer the question. Check Gemini and ChromaDB configuration.",
        ) from exc
