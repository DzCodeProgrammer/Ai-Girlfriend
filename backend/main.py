from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from openai import APIConnectionError, APIStatusError, AuthenticationError, RateLimitError
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import get_db, init_db
from backend.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationOut,
    HealthResponse,
    MessageOut,
    ProactiveResponse,
    RelationshipOut,
)
from backend.services.chat_orchestrator import ChatOrchestrator
from backend.services.proactive_service import ProactiveService

logger = logging.getLogger(__name__)


def _openai_error_detail(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, RateLimitError):
        return 429, (
            "API quota exceeded. Check your Gemini free tier limits at "
            "https://aistudio.google.com and retry later."
        )
    if isinstance(exc, AuthenticationError):
        return 401, "Invalid API key. Check OPENAI_API_KEY in your .env file."
    if isinstance(exc, APIConnectionError):
        return 503, "Cannot reach AI API. Check your internet connection."
    if isinstance(exc, APIStatusError):
        return exc.status_code or 502, f"AI API error: {exc.message}"
    return 500, f"Chat failed: {exc}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI GF Backend", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(status="ok", model=settings.openai_model)


@app.get("/conversations", response_model=list[ConversationOut])
def list_conversations(db: Session = Depends(get_db)):
    orch = ChatOrchestrator(db)
    return orch.list_conversations()


@app.post("/conversations", response_model=ConversationOut)
def create_conversation(db: Session = Depends(get_db)):
    orch = ChatOrchestrator(db)
    return orch.create_conversation()


@app.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_messages(conversation_id: int, db: Session = Depends(get_db)):
    orch = ChatOrchestrator(db)
    return orch.get_messages(conversation_id)


@app.get("/conversations/{conversation_id}/relationship", response_model=RelationshipOut)
def get_relationship(conversation_id: int, db: Session = Depends(get_db)):
    orch = ChatOrchestrator(db)
    return orch.relationship.to_dict(conversation_id)


@app.post("/conversations/{conversation_id}/chat", response_model=ChatResponse)
def chat(conversation_id: int, body: ChatRequest, db: Session = Depends(get_db)):
    orch = ChatOrchestrator(db)
    try:
        result = orch.chat(conversation_id, body.message.strip())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RateLimitError, AuthenticationError, APIConnectionError, APIStatusError) as exc:
        status, detail = _openai_error_detail(exc)
        logger.error("OpenAI error: %s", exc)
        raise HTTPException(status_code=status, detail=detail) from exc
    except Exception as exc:
        logger.exception("Chat failed")
        raise HTTPException(status_code=500, detail=f"Chat failed: {exc}") from exc
    return result


@app.post("/conversations/{conversation_id}/proactive", response_model=ProactiveResponse)
def check_proactive(conversation_id: int, db: Session = Depends(get_db)):
    service = ProactiveService(db)
    try:
        result = service.check_and_send(conversation_id)
    except (RateLimitError, AuthenticationError, APIConnectionError, APIStatusError) as exc:
        status, detail = _openai_error_detail(exc)
        logger.error("Proactive OpenAI error: %s", exc)
        raise HTTPException(status_code=status, detail=detail) from exc
    except Exception as exc:
        logger.exception("Proactive message failed")
        raise HTTPException(status_code=500, detail=f"Proactive failed: {exc}") from exc
    return result
