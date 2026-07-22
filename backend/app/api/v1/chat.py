from collections.abc import AsyncGenerator
import json
from datetime import date
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.core.config import settings
from app.models.daily_usage_limit import DailyUsageLimit
from app.models.message import Message
from app.models.message_reference import MessageReference
from app.repositories.daily_usage_limit_repository import DailyUsageLimitRepository
from app.repositories.message_reference_repository import MessageReferenceRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.session_repository import SessionRepository
from app.schemas.chat import ChatStreamRequest
from app.services.intent_service import IntentService
from app.services.rag_service import RagService
from app.services.suggestion_service import FollowUpSuggestionService
from app.utils.sse import SseBuilder

router = APIRouter()


@router.post("/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """问答流式接口。

    参数:
        payload: 问答请求体。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        SSE 流式响应。
    """
    if len(payload.question) > settings.question_max_length:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="问题长度超出限制")

    session_repository = SessionRepository(db)
    session = session_repository.get_by_id_and_user(payload.session_id, user_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    usage_repository = DailyUsageLimitRepository(db)
    today = date.today()
    usage_record = usage_repository.get_by_user_and_date(user_id, today)
    if usage_record is None:
        usage_record = usage_repository.create(
            DailyUsageLimit(user_id=user_id, usage_date=today, question_count=0, limit_count=settings.user_daily_question_limit)
        )
    if usage_record.question_count >= usage_record.limit_count:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="今日提问次数已达上限")
    usage_record.question_count += 1
    usage_repository.save(usage_record)

    message_repository = MessageRepository(db)
    intent_analysis = await IntentService().analyze(payload.question)
    intent = intent_analysis.primary_intent
    user_message = Message(
        session_id=payload.session_id,
        user_id=user_id,
        role="user",
        content=payload.question,
        intent=intent,
        intent_confidence=intent_analysis.confidence,
        intent_detail=json.dumps(intent_analysis.to_public_dict(), ensure_ascii=False),
    )
    message_repository.create(user_message)
    recent_messages = message_repository.list_by_session(payload.session_id)
    rag_service = RagService(db)
    suggestion_service = FollowUpSuggestionService()
    started_at = monotonic()

    async def event_generator() -> AsyncGenerator[str, None]:
        """生成问答 SSE 事件流。

        返回:
            逐段返回给前端的 SSE 字符串流。
        """
        assistant_message: Message | None = None
        yield SseBuilder.comment("chat stream connected")
        yield SseBuilder.build(
            "question.intent",
            {
                "session_id": payload.session_id,
                "message_id": user_message.id,
                "intent": intent,
                "intent_detail": intent_analysis.to_public_dict(),
            },
        )
        try:
            plan = await rag_service.answer(payload.question, recent_messages, intent=intent, intent_analysis=intent_analysis)
            assistant_message = message_repository.create(
                Message(
                    session_id=payload.session_id,
                    user_id=user_id,
                    role="assistant",
                    content="",
                    retrieval_status=plan.retrieval_status,
                    llm_model=settings.llm_model,
                )
            )

            answer_parts: list[str] = []
            async for chunk in plan.stream:
                if not chunk:
                    continue
                answer_parts.append(chunk)
                yield SseBuilder.build(
                    "answer.delta",
                    {"session_id": payload.session_id, "message_id": assistant_message.id, "delta": chunk},
                )

            answer_text = "".join(answer_parts)
            if plan.retrieval_status != "empty" and not answer_text.strip():
                raise RuntimeError("模型未返回有效内容")

            reference_repository = MessageReferenceRepository(db)
            reference_repository.create_many(
                [
                    MessageReference(
                        message_id=assistant_message.id,
                        document_id=reference.document_id,
                        chunk_id=reference.chunk_id,
                        chunk_index=reference.chunk_index,
                        snippet=reference.snippet,
                        score=reference.score,
                    )
                    for reference in plan.references
                ]
            )

            assistant_message.content = answer_text
            assistant_message.retrieval_status = plan.retrieval_status
            assistant_message.llm_model = settings.llm_model
            assistant_message.latency_ms = int((monotonic() - started_at) * 1000)
            message_repository.save(assistant_message)

            if plan.references:
                yield SseBuilder.build(
                    "answer.references",
                    {"message_id": assistant_message.id, "references": [reference.model_dump() for reference in plan.references]},
                )

            suggestions = suggestion_service.build(
                question=payload.question,
                answer=answer_text,
                intent=intent,
                references=plan.references,
                retrieval_status=plan.retrieval_status,
            )
            if suggestions:
                yield SseBuilder.build(
                    "answer.suggestions",
                    {"message_id": assistant_message.id, "suggestions": suggestions},
                )

            session_repository.touch(payload.session_id)
            yield SseBuilder.build("answer.done", {"message_id": assistant_message.id, "status": "success"})
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            error_message = "问答服务暂时不可用，请稍后重试。"
            if assistant_message is None:
                assistant_message = message_repository.create(
                    Message(
                        session_id=payload.session_id,
                        user_id=user_id,
                        role="assistant",
                        content=error_message,
                        retrieval_status="error",
                        error_summary=str(exc)[:255],
                        llm_model=settings.llm_model,
                        latency_ms=int((monotonic() - started_at) * 1000),
                    )
                )
            else:
                assistant_message.content = error_message
                assistant_message.retrieval_status = "error"
                assistant_message.error_summary = str(exc)[:255]
                assistant_message.latency_ms = int((monotonic() - started_at) * 1000)
                message_repository.save(assistant_message)

            session_repository.touch(payload.session_id)
            yield SseBuilder.build(
                "answer.error",
                {"session_id": payload.session_id, "message_id": assistant_message.id, "message": error_message},
            )
            yield SseBuilder.build("answer.done", {"message_id": assistant_message.id, "status": "error"})

    return StreamingResponse(event_generator(), media_type="text/event-stream")
