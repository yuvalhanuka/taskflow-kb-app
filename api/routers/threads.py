"""Chat thread endpoints."""

import logging

from fastapi import APIRouter, HTTPException, Response

from api.dependencies import ContainerDep, get_or_404
from api.schemas import MessageFeedbackRequest, PostMessageRequest, ReplyResponse
from services.agents.chat_messages import ChatMessage
from services.chat.thread_repository import RunStatus, Thread, ThreadKind
from src.schemas import Trigger

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/threads", tags=["threads"])


@router.get("")
def list_threads(kind: ThreadKind, container: ContainerDep) -> list[Thread]:
    """List threads of one kind, newest activity first."""
    return container.threads.list(kind)


@router.get("/{thread_id}/messages")
async def get_messages(
    thread_id: str, kind: ThreadKind, container: ContainerDep
) -> list[ChatMessage]:
    """Return the visible messages of a thread (empty for an unknown thread)."""
    return await container.runner.messages(thread_id, kind)


@router.post("/{thread_id}/read", status_code=204)
def mark_read(thread_id: str, container: ContainerDep) -> Response:
    """Mark a thread as read."""
    container.threads.mark_read(thread_id)
    return Response(status_code=204)


@router.post("/{thread_id}/messages")
async def post_message(
    thread_id: str, body: PostMessageRequest, container: ContainerDep
) -> ReplyResponse:
    """Send a user message to the agent that owns the thread."""
    if body.kind is ThreadKind.EDITOR:
        reply = await container.runner.message_editor(thread_id, body.content, Trigger.MANUAL)
    else:
        reply = await container.runner.ask(thread_id, body.content)
    return ReplyResponse(reply=reply)


@router.post("/{thread_id}/retry", status_code=202)
async def retry_run(thread_id: str, container: ContainerDep) -> Response:
    """Continue the failed agent run of a thread in the background.

    Raises:
        HTTPException: 404 for an unknown thread, 409 when its latest run did not fail.
    """
    thread = get_or_404(container.threads.get(thread_id), "Thread not found")
    if thread.run_status is not RunStatus.FAILED:
        raise HTTPException(status_code=409, detail="There is no failed run to retry.")
    container.runner.retry(thread)
    return Response(status_code=202)


@router.post("/{thread_id}/messages/{message_id}/feedback", status_code=204)
async def rate_message(
    thread_id: str, message_id: str, body: MessageFeedbackRequest, container: ContainerDep
) -> Response:
    """Log a thumbs up or down on an agent reply.

    Raises:
        HTTPException: 404 when the thread has no such agent reply.
    """
    messages = await container.runner.messages(thread_id, body.kind)
    replies = (m for m in messages if m.role == "assistant" and m.id == message_id)
    reply = get_or_404(next(replies, None), "Reply not found")
    logger.info(
        "Message feedback: rating=%s kind=%s thread=%s message=%s reply=%r",
        body.rating,
        body.kind.value,
        thread_id,
        message_id,
        reply.content,
    )
    return Response(status_code=204)
