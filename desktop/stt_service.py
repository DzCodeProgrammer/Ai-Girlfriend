import base64
import logging
import re
from pathlib import Path

import httpx
from PySide6.QtCore import QThread, Signal

from backend.config import settings

logger = logging.getLogger("luna.stt")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _clean_transcript(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```.*?\n", "", text)
    text = re.sub(r"\n```$", "", text)
    text = text.strip('"').strip("'").strip()
    return text.strip()


class SttWorker(QThread):
    finished_text = Signal(str)
    error = Signal(str)

    def __init__(self, wav_path: str):
        super().__init__()
        self.wav_path = wav_path

    def run(self):
        try:
            text = _clean_transcript(self._transcribe(self.wav_path))
            if not text:
                self.error.emit("Suara tidak terdengar — bicara lebih keras/dekat mic")
                return
            logger.info("STT ok: %s", text[:80])
            self.finished_text.emit(text)
        except Exception as exc:
            logger.exception("STT failed for %s", self.wav_path)
            self.error.emit(str(exc))

    def _transcribe(self, wav_path: str) -> str:
        audio_bytes = Path(wav_path).read_bytes()
        size = len(audio_bytes)
        if size < 1000:
            raise RuntimeError("Audio terlalu pendek — bicara lebih lama")

        audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
        models = [settings.stt_model]
        if settings.openai_model not in models:
            models.append(settings.openai_model)

        last_error = ""
        for model in models:
            try:
                text = self._call_gemini_stt(model, audio_b64, size)
                if text:
                    return text
            except Exception as exc:
                last_error = str(exc)
                logger.warning("STT model %s failed: %s", model, exc)

        raise RuntimeError(last_error or "STT gagal — coba lagi")

    def _call_gemini_stt(self, model: str, audio_b64: str, size: int) -> str:
        url = GEMINI_URL.format(model=model)
        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "Transcribe the following audio. "
                                "Return ONLY the exact words spoken. "
                                "Keep Indonesian if spoken in Indonesian. "
                                "No punctuation labels, no explanation."
                            )
                        },
                        {
                            "inline_data": {
                                "mime_type": "audio/wav",
                                "data": audio_b64,
                            }
                        },
                    ]
                }
            ]
        }
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(
                url,
                params={"key": settings.openai_api_key},
                json=payload,
            )
            if resp.status_code != 200:
                detail = resp.text[:300]
                raise RuntimeError(f"STT API {resp.status_code}: {detail}")
            data = resp.json()

        candidates = data.get("candidates", [])
        if not candidates:
            block = data.get("promptFeedback", {})
            raise RuntimeError(f"STT kosong: {block or data}")

        parts = candidates[0].get("content", {}).get("parts", [])
        if not parts:
            raise RuntimeError("STT tidak ada teks — coba bicara lebih jelas")

        text = parts[0].get("text", "")
        logger.info("STT model=%s bytes=%d text_len=%d", model, size, len(text))
        return text