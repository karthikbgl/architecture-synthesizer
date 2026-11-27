"""Conversational UI architecture studio endpoints backed by ConversationService."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, status

from archsynth.api.deps import get_container, get_current_user
from archsynth.api.schemas import SendChatRequest
from archsynth.container import AppContainer
from archsynth.domain.models import ChatMessageRecord, UserRecord

router = APIRouter(prefix="/projects/{project_id}/chat", tags=["chat"])


@router.post("", response_model=List[ChatMessageRecord], status_code=status.HTTP_201_CREATED)
def send_message(
    project_id: str,
    payload: SendChatRequest,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[ChatMessageRecord]:
    return container.conversations.send_message(current_user, project_id, payload.content)


@router.get("", response_model=List[ChatMessageRecord])
def list_messages(
    project_id: str,
    current_user: UserRecord = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
) -> List[ChatMessageRecord]:
    return container.conversations.list_messages(current_user, project_id)
