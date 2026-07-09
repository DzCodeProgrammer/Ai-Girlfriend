from datetime import datetime

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class MessageOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    role: str
    content: str
    emotion: str | None = None
    created_at: datetime | None = None


class ConversationOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class RelationshipOut(BaseModel):
    affection: float
    trust: float
    familiarity: float
    mood: str
    stage: str


class ChatResponse(BaseModel):
    user_message: MessageOut
    assistant_message: MessageOut
    relationship: RelationshipOut
    detected_emotion: str
    intensity: float
    memories_stored: int
    stage: str


class HealthResponse(BaseModel):
    status: str
    model: str


class ProactiveResponse(BaseModel):
    sent: bool
    trigger: str | None = None
    reason: str | None = None
    message: MessageOut | None = None
    relationship: RelationshipOut | None = None
