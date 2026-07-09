from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.database.models import Memory


class MemoryManager:
    CATEGORIES = ("general", "preference", "fact", "event", "emotion")

    def __init__(self, db: Session):
        self.db = db

    def store(
        self,
        content: str,
        category: str = "general",
        importance: float = 0.5,
        conversation_id: int | None = None,
    ) -> Memory:
        memory = Memory(
            conversation_id=conversation_id,
            category=category if category in self.CATEGORIES else "general",
            content=content.strip(),
            importance=max(0.0, min(1.0, importance)),
        )
        self.db.add(memory)
        self.db.commit()
        self.db.refresh(memory)
        return memory

    def get_recent(self, limit: int = 10, conversation_id: int | None = None) -> list[Memory]:
        query = self.db.query(Memory)
        if conversation_id is not None:
            query = query.filter(Memory.conversation_id == conversation_id)
        return query.order_by(desc(Memory.created_at)).limit(limit).all()

    def get_important(self, limit: int = 8, conversation_id: int | None = None) -> list[Memory]:
        query = self.db.query(Memory)
        if conversation_id is not None:
            query = query.filter(Memory.conversation_id == conversation_id)
        return query.order_by(desc(Memory.importance), desc(Memory.created_at)).limit(limit).all()

    def format_for_prompt(self, conversation_id: int | None = None) -> str:
        important = self.get_important(limit=6, conversation_id=conversation_id)
        recent = self.get_recent(limit=4, conversation_id=conversation_id)
        seen_ids: set[int] = set()
        lines: list[str] = []

        for memory in important + recent:
            if memory.id in seen_ids:
                continue
            seen_ids.add(memory.id)
            lines.append(f"- [{memory.category}] {memory.content}")

        if not lines:
            return "No stored memories yet."
        return "\n".join(lines)

    def extract_and_store(
        self,
        user_message: str,
        assistant_reply: str,
        conversation_id: int | None = None,
    ) -> list[Memory]:
        stored: list[Memory] = []
        lower = user_message.lower()

        preference_markers = ("i like", "i love", "i hate", "my favorite", "i prefer", "i enjoy")
        fact_markers = ("my name is", "i am", "i work", "i live", "i'm from", "call me")

        if any(marker in lower for marker in preference_markers):
            stored.append(
                self.store(user_message, category="preference", importance=0.8, conversation_id=conversation_id)
            )
        elif any(marker in lower for marker in fact_markers):
            stored.append(
                self.store(user_message, category="fact", importance=0.85, conversation_id=conversation_id)
            )
        elif len(user_message.split()) >= 8:
            stored.append(
                self.store(user_message, category="general", importance=0.55, conversation_id=conversation_id)
            )

        if "remember" in lower or "don't forget" in lower:
            stored.append(
                self.store(user_message, category="event", importance=0.95, conversation_id=conversation_id)
            )

        return stored
