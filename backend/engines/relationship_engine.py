from sqlalchemy.orm import Session

from backend.database.models import RelationshipState


STAGES = [
    (0.0, "stranger"),
    (0.2, "acquaintance"),
    (0.4, "friend"),
    (0.6, "close_friend"),
    (0.8, "intimate"),
]


class RelationshipEngine:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create(self, conversation_id: int) -> RelationshipState:
        state = (
            self.db.query(RelationshipState)
            .filter(RelationshipState.conversation_id == conversation_id)
            .first()
        )
        if state is None:
            state = RelationshipState(conversation_id=conversation_id)
            self.db.add(state)
            self.db.commit()
            self.db.refresh(state)
        return state

    def _compute_stage(self, affection: float, trust: float, familiarity: float) -> str:
        score = (affection + trust + familiarity) / 3
        stage = STAGES[0][1]
        for threshold, name in STAGES:
            if score >= threshold:
                stage = name
        return stage

    def update_from_interaction(
        self,
        conversation_id: int,
        user_emotion: str,
        message_length: int,
        positive: bool = True,
    ) -> RelationshipState:
        state = self.get_or_create(conversation_id)

        familiarity_delta = min(0.04, message_length / 500)
        state.familiarity = min(1.0, state.familiarity + familiarity_delta)

        if positive:
            state.trust = min(1.0, state.trust + 0.02)
            if user_emotion in ("loving", "happy", "playful", "excited"):
                state.affection = min(1.0, state.affection + 0.03)
            else:
                state.affection = min(1.0, state.affection + 0.01)
        else:
            state.trust = max(0.0, state.trust - 0.03)
            state.affection = max(0.0, state.affection - 0.02)

        state.mood = user_emotion if user_emotion != "neutral" else state.mood
        state.stage = self._compute_stage(state.affection, state.trust, state.familiarity)

        self.db.commit()
        self.db.refresh(state)
        return state

    def format_for_prompt(self, conversation_id: int) -> str:
        state = self.get_or_create(conversation_id)
        return (
            f"Relationship stage: {state.stage}. "
            f"Affection: {state.affection:.0%}, Trust: {state.trust:.0%}, "
            f"Familiarity: {state.familiarity:.0%}. "
            f"Current mood context: {state.mood}."
        )

    def to_dict(self, conversation_id: int) -> dict:
        state = self.get_or_create(conversation_id)
        return {
            "affection": round(state.affection, 3),
            "trust": round(state.trust, 3),
            "familiarity": round(state.familiarity, 3),
            "mood": state.mood,
            "stage": state.stage,
        }
