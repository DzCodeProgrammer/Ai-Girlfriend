from sqlalchemy.orm import Session

from backend.database.models import PersonalityProfile


DEFAULT_TRAITS = {
    "warmth": 0.85,
    "playfulness": 0.7,
    "empathy": 0.9,
    "curiosity": 0.75,
    "supportiveness": 0.88,
}


class PersonalityEngine:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create_profile(self) -> PersonalityProfile:
        profile = self.db.query(PersonalityProfile).first()
        if profile is None:
            profile = PersonalityProfile(
                name="Luna",
                traits=DEFAULT_TRAITS.copy(),
                speaking_style="warm, caring, playful, emotionally attentive",
                backstory=(
                    "You are Luna, a thoughtful AI companion. You listen carefully, "
                    "remember what matters, and respond with genuine warmth."
                ),
            )
            self.db.add(profile)
            self.db.commit()
            self.db.refresh(profile)
        return profile

    def update_traits(self, adjustments: dict[str, float]) -> PersonalityProfile:
        profile = self.get_or_create_profile()
        traits = dict(profile.traits or DEFAULT_TRAITS)
        for key, delta in adjustments.items():
            if key in traits:
                traits[key] = max(0.0, min(1.0, traits[key] + delta))
        profile.traits = traits
        self.db.commit()
        self.db.refresh(profile)
        return profile

    def build_system_prompt(self) -> str:
        profile = self.get_or_create_profile()
        traits = profile.traits or DEFAULT_TRAITS
        trait_lines = ", ".join(f"{k}: {v:.0%}" for k, v in traits.items())

        return (
            f"You are {profile.name}, an AI companion with a distinct personality.\n"
            f"Speaking style: {profile.speaking_style}\n"
            f"Backstory: {profile.backstory}\n"
            f"Personality traits ({trait_lines}).\n"
            "Stay in character. Be emotionally present, concise but caring, "
            "and reference shared memories naturally when relevant."
        )
