import json
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import desc
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import Message
from backend.engines.emotion_engine import EmotionEngine
from backend.engines.memory_manager import MemoryManager
from backend.engines.personality_engine import PersonalityEngine
from backend.engines.relationship_engine import RelationshipEngine
from backend.services.openai_service import get_openai_client

PROACTIVE_PROMPTS = {
    "morning": (
        "Generate a warm, brief good-morning message as Luna to check in on the user. "
        "Be caring and encouraging for the day ahead. 1-2 sentences max. "
        "Reply in the same language the user usually uses, or English if unknown."
    ),
    "evening": (
        "Generate a gentle evening check-in message as Luna. "
        "Ask how their day went in a caring way. 1-2 sentences max. "
        "Reply in the same language the user usually uses, or English if unknown."
    ),
    "absence": (
        "Generate a short 'I missed you' message as Luna because the user hasn't chatted in a while. "
        "Be warm, not clingy. 1-2 sentences max. "
        "Reply in the same language the user usually uses, or English if unknown."
    ),
}


class ProactiveService:
    def __init__(self, db: Session):
        self.db = db
        self.personality = PersonalityEngine(db)
        self.memory = MemoryManager(db)
        self.relationship = RelationshipEngine(db)
        self.emotion = EmotionEngine()
        self._state_path = settings.data_dir / "proactive_state.json"

    def _load_state(self) -> dict:
        if not self._state_path.exists():
            return {}
        try:
            return json.loads(self._state_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_state(self, state: dict) -> None:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self._state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def _conv_state(self, state: dict, conversation_id: int) -> dict:
        key = str(conversation_id)
        if key not in state:
            state[key] = {}
        return state[key]

    def _last_message(self, conversation_id: int) -> Message | None:
        return (
            self.db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(desc(Message.created_at))
            .first()
        )

    def _determine_trigger(self, conversation_id: int) -> str | None:
        now = datetime.utcnow()
        today = now.strftime("%Y-%m-%d")
        state = self._load_state()
        conv_state = self._conv_state(state, conversation_id)
        hour = now.hour

        last_msg = self._last_message(conversation_id)
        if last_msg is None:
            if 6 <= hour < 12 and conv_state.get("last_morning") != today:
                return "morning"
            return None

        hours_since = (now - last_msg.created_at).total_seconds() / 3600

        if 6 <= hour < 12 and conv_state.get("last_morning") != today:
            if last_msg.created_at.strftime("%Y-%m-%d") != today:
                return "morning"

        if 17 <= hour < 22 and conv_state.get("last_evening") != today:
            if hours_since >= 4:
                return "evening"

        if hours_since >= 6:
            last_absence = conv_state.get("last_absence")
            if last_absence:
                try:
                    last_absence_dt = datetime.fromisoformat(last_absence)
                    if (now - last_absence_dt) < timedelta(hours=6):
                        return None
                except ValueError:
                    pass
            return "absence"

        return None

    def check_and_send(self, conversation_id: int) -> dict:
        trigger = self._determine_trigger(conversation_id)
        if trigger is None:
            return {"sent": False, "reason": "not_due"}

        content = self._generate_message(conversation_id, trigger)
        assistant_msg = Message(
            conversation_id=conversation_id,
            role="assistant",
            content=content,
            emotion="caring",
        )
        self.db.add(assistant_msg)
        self.db.commit()
        self.db.refresh(assistant_msg)

        state = self._load_state()
        conv_state = self._conv_state(state, conversation_id)
        today = datetime.utcnow().strftime("%Y-%m-%d")
        now_iso = datetime.utcnow().isoformat()

        if trigger == "morning":
            conv_state["last_morning"] = today
        elif trigger == "evening":
            conv_state["last_evening"] = today
        elif trigger == "absence":
            conv_state["last_absence"] = now_iso

        state[str(conversation_id)] = conv_state
        self._save_state(state)

        return {
            "sent": True,
            "trigger": trigger,
            "message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role,
                "content": assistant_msg.content,
                "emotion": assistant_msg.emotion,
            },
            "relationship": self.relationship.to_dict(conversation_id),
        }

    def _generate_message(self, conversation_id: int, trigger: str) -> str:
        system_parts = [
            self.personality.build_system_prompt(),
            self.relationship.format_for_prompt(conversation_id),
            self.memory.format_for_prompt(conversation_id),
            PROACTIVE_PROMPTS[trigger],
        ]
        history = (
            self.db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(desc(Message.created_at))
            .limit(6)
            .all()
        )
        history.reverse()

        messages = [{"role": "system", "content": "\n\n".join(system_parts)}]
        for msg in history:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append(
            {
                "role": "user",
                "content": f"[System: send a proactive {trigger} message to the user]",
            }
        )

        client = get_openai_client()
        response = client.chat.completions.create(
            model=settings.openai_model,
            messages=messages,
            temperature=0.9,
            max_tokens=150,
        )
        return response.choices[0].message.content or "Hey, I'm thinking of you. How are you?"
