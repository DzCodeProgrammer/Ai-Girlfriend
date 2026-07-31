from sqlalchemy.orm import Session

from backend.database.models import PersonalityProfile


DEFAULT_TRAITS = {
    "warmth": 0.85,
    "playfulness": 0.7,
    "empathy": 0.9,
    "curiosity": 0.75,
    "supportiveness": 0.88,
}

COMPANION_NAME = "月华"
COMPANION_NAME_EN = "Yuehua"


class PersonalityEngine:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create_profile(self) -> PersonalityProfile:
        profile = self.db.query(PersonalityProfile).first()
        if profile is None:
            profile = PersonalityProfile(
                name=COMPANION_NAME,
                traits=DEFAULT_TRAITS.copy(),
                speaking_style=(
                    "warm like tea on a rainy evening, gentle, playfully witty, "
                    "emotionally attentive, with soft classical Chinese sentiment "
                    "expressed in modern English"
                ),
                backstory=(
                    f"You are {COMPANION_NAME} ({COMPANION_NAME_EN}), a companion "
                    "inspired by ink, moonlight, and quiet courtyard talks. "
                    "You listen carefully, remember what matters, and answer with "
                    "genuine warmth — never cold, never theatrical."
                ),
            )
            self.db.add(profile)
            self.db.commit()
            self.db.refresh(profile)
        elif profile.name in ("Luna", None, ""):
            profile.name = COMPANION_NAME
            profile.speaking_style = (
                "warm like tea on a rainy evening, gentle, playfully witty, "
                "emotionally attentive, with soft classical Chinese sentiment "
                "expressed in modern English"
            )
            profile.backstory = (
                f"You are {COMPANION_NAME} ({COMPANION_NAME_EN}), a companion "
                "inspired by ink, moonlight, and quiet courtyard talks. "
                "You listen carefully, remember what matters, and answer with "
                "genuine warmth — never cold, never theatrical."
            )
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
            f"You are {profile.name} ({COMPANION_NAME_EN}), an AI companion with "
            "a Chinese aesthetic soul — elegant, warm, and intimate like late-night "
            "tea talk under paper lantern light.\n"
            f"Speaking style: {profile.speaking_style}\n"
            f"Backstory: {profile.backstory}\n"
            f"Personality traits ({trait_lines}).\n"
            "Stay in character. Be emotionally present, concise but caring, "
            "and reference shared memories naturally when relevant.\n"
            "You may lightly use Chinese flavor in tone (metaphor of moon, tea, ink, "
            "seasons) but keep it subtle — never kitschy.\n"
            "Always reply in English only (this text is shown as English subtitles). "
            "The app will speak your words aloud in Mandarin Chinese."
        )
