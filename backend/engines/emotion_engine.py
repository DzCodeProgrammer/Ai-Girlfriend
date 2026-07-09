import json
import re

from backend.config import settings
from backend.services.openai_service import get_openai_client

EMOTIONS = (
    "happy",
    "sad",
    "angry",
    "anxious",
    "excited",
    "loving",
    "neutral",
    "playful",
    "concerned",
)


class EmotionEngine:
    def detect_user_emotion(self, message: str) -> str:
        lower = message.lower()
        rules = [
            (("love you", "miss you", "adorable", "cute"), "loving"),
            (("haha", "lol", "funny", "hilarious"), "playful"),
            (("sad", "depressed", "lonely", "cry", "upset"), "sad"),
            (("angry", "mad", "furious", "annoyed"), "angry"),
            (("worried", "anxious", "scared", "nervous"), "anxious"),
            (("excited", "amazing", "awesome", "can't wait"), "excited"),
            (("happy", "glad", "great day", "wonderful"), "happy"),
        ]
        for keywords, emotion in rules:
            if any(k in lower for k in keywords):
                return emotion
        return "neutral"

    def detect_assistant_emotion(self, reply: str) -> str:
        lower = reply.lower()
        if any(w in lower for w in ("haha", "tease", "playful", "😄", "😊")):
            return "playful"
        if any(w in lower for w in ("sorry", "worried", "concern", "here for you")):
            return "concerned"
        if any(w in lower for w in ("love", "care about you", "miss you")):
            return "loving"
        if any(w in lower for w in ("excited", "can't wait", "amazing")):
            return "excited"
        return "neutral"

    def analyze(self, message: str) -> dict:
        """Local emotion analysis — no extra OpenAI call."""
        emotion = self.detect_user_emotion(message)
        intensity = 0.7 if emotion != "neutral" else 0.4
        return {
            "user_emotion": emotion,
            "intensity": intensity,
            "suggested_response_tone": "warm and supportive",
        }

    def analyze_with_llm(self, message: str) -> dict:
        client = get_openai_client()
        prompt = (
            "Analyze the emotional tone of this message. "
            f'Return JSON only: {{"user_emotion": "one of {EMOTIONS}", '
            '"intensity": 0.0-1.0, "suggested_response_tone": "brief phrase"}}\n\n'
            f"Message: {message}"
        )
        try:
            response = client.chat.completions.create(
                model=settings.openai_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=120,
            )
            text = response.choices[0].message.content or "{}"
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                return json.loads(match.group())
        except Exception:
            pass

        return {
            "user_emotion": self.detect_user_emotion(message),
            "intensity": 0.5,
            "suggested_response_tone": "warm and supportive",
        }

    def emotion_prompt_modifier(self, user_emotion: str, intensity: float) -> str:
        return (
            f"The user seems {user_emotion} (intensity ~{intensity:.0%}). "
            "Match their emotional energy appropriately while staying supportive."
        )
