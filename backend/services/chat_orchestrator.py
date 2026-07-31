from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import Conversation, Message
from backend.engines.emotion_engine import EmotionEngine
from backend.engines.memory_manager import MemoryManager
from backend.engines.personality_engine import PersonalityEngine
from backend.engines.relationship_engine import RelationshipEngine
from backend.rag.rag_system import get_rag_system
from backend.services.openai_service import get_openai_client


class ChatOrchestrator:
    def __init__(self, db: Session):
        self.db = db
        self.memory = MemoryManager(db)
        self.personality = PersonalityEngine(db)
        self.emotion = EmotionEngine()
        self.relationship = RelationshipEngine(db)
        self.rag = get_rag_system()

    def list_conversations(self) -> list[Conversation]:
        return self.db.query(Conversation).order_by(Conversation.updated_at.desc()).all()

    def create_conversation(self, title: str = "新语 · New Chat") -> Conversation:
        conv = Conversation(title=title)
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        self.relationship.get_or_create(conv.id)
        return conv

    def get_messages(self, conversation_id: int) -> list[Message]:
        return (
            self.db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .all()
        )

    def _build_messages(self, conversation_id: int, user_message: str) -> list[dict]:
        emotion_data = self.emotion.analyze(user_message)
        user_emotion = emotion_data.get("user_emotion", "neutral")
        intensity = float(emotion_data.get("intensity", 0.5))

        system_parts = [
            self.personality.build_system_prompt(),
            self.relationship.format_for_prompt(conversation_id),
            self.memory.format_for_prompt(conversation_id),
            self.rag.format_for_prompt(user_message),
            self.emotion.emotion_prompt_modifier(user_emotion, intensity),
        ]
        system_prompt = "\n\n".join(system_parts)

        history = self.get_messages(conversation_id)[-12:]
        messages = [{"role": "system", "content": system_prompt}]
        for msg in history:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append({"role": "user", "content": user_message})
        return messages, user_emotion, intensity

    def chat(self, conversation_id: int, user_message: str) -> dict:
        conv = self.db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if conv is None:
            raise ValueError("Conversation not found")

        messages, user_emotion, intensity = self._build_messages(conversation_id, user_message)

        client = get_openai_client()
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.85,
            max_tokens=600,
        )
        assistant_reply = response.choices[0].message.content or "I'm here with you."

        user_msg = Message(
            conversation_id=conversation_id,
            role="user",
            content=user_message,
            emotion=user_emotion,
        )
        assistant_emotion = self.emotion.detect_assistant_emotion(assistant_reply)
        assistant_msg = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=assistant_reply,
            emotion=assistant_emotion,
        )
        self.db.add(user_msg)
        self.db.add(assistant_msg)

        if conv.title in ("New Chat", "新语 · New Chat") and len(user_message) > 0:
            conv.title = user_message[:40] + ("..." if len(user_message) > 40 else "")

        self.db.commit()
        self.db.refresh(user_msg)
        self.db.refresh(assistant_msg)

        stored = self.memory.extract_and_store(user_message, assistant_reply, conversation_id)
        for mem in stored:
            try:
                self.rag.add_document(
                    doc_id=f"mem_{mem.id}",
                    text=mem.content,
                    metadata={"category": mem.category, "conversation_id": str(conversation_id)},
                )
            except Exception:
                pass  # RAG is optional; don't fail chat if embedding fails

        rel_state = self.relationship.update_from_interaction(
            conversation_id=conversation_id,
            user_emotion=user_emotion,
            message_length=len(user_message),
            positive=user_emotion not in ("angry", "sad"),
        )

        return {
            "user_message": {
                "id": user_msg.id,
                "role": user_msg.role,
                "content": user_msg.content,
                "emotion": user_msg.emotion,
            },
            "assistant_message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role,
                "content": assistant_msg.content,
                "emotion": assistant_msg.emotion,
            },
            "relationship": self.relationship.to_dict(conversation_id),
            "detected_emotion": user_emotion,
            "intensity": intensity,
            "memories_stored": len(stored),
            "stage": rel_state.stage,
        }
