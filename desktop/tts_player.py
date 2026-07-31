import base64
import re
import tempfile
import wave
from pathlib import Path

import httpx
from PySide6.QtCore import QObject, QThread, Signal

from backend.config import settings

GEMINI_TTS_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)
MAX_TTS_CHARS = 500


def _clean_text_for_speech(text: str) -> str:
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)  # emoji
    text = re.sub(r"\*+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TTS_CHARS]


def _translate_to_chinese(text: str) -> str:
    """Translate English subtitle text to Mandarin for speech fallbacks."""
    if re.search(r"[\u4e00-\u9fff]", text):
        return text
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.openai_model}:generateContent"
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "Translate the following into natural spoken Mandarin Chinese. "
                            "Output only the Chinese translation, nothing else.\n\n"
                            f"{text}"
                        )
                    }
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512},
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(url, params={"key": settings.openai_api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()
    translated = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    return _clean_text_for_speech(translated) or text


class GeminiTtsWorker(QThread):
    ready = Signal(str)
    error = Signal(str)

    def __init__(self, text: str, voice: str | None = None, model: str | None = None):
        super().__init__()
        self.text = _clean_text_for_speech(text)
        self.voice = voice or settings.tts_voice
        self.model = model or settings.tts_model

    def run(self):
        try:
            path = self._generate()
            self.ready.emit(path)
        except Exception as exc:
            self.error.emit(str(exc))

    def _generate(self) -> str:
        prompt = (
            "You are 月华, a gentle Chinese female companion. "
            "Say the following in Mandarin Chinese (普通话), warm and soft like tea talk. "
            "Translate the English text into natural spoken Chinese, then speak only Chinese. "
            "Do not speak English aloud.\n\n"
            f"{self.text}"
        )
        url = GEMINI_TTS_URL.format(model=self.model)
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": self.voice},
                    }
                },
            },
        }
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(url, params={"key": settings.openai_api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()

        parts = data["candidates"][0]["content"]["parts"][0]
        inline = parts.get("inlineData") or parts.get("inline_data")
        if not inline:
            raise RuntimeError("No audio data in Gemini TTS response")

        pcm = base64.b64decode(inline["data"])
        wav_path = Path(tempfile.gettempdir()) / f"luna_gemini_{id(self)}.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        return str(wav_path)


class GttsWorker(QThread):
    ready = Signal(str)
    error = Signal(str)

    def __init__(self, text: str, lang: str = "zh-CN"):
        super().__init__()
        self.text = _clean_text_for_speech(text)
        self.lang = lang

    def run(self):
        try:
            from gtts import gTTS

            speech_text = _translate_to_chinese(self.text)
            path = Path(tempfile.gettempdir()) / f"luna_gtts_{id(self)}.mp3"
            gTTS(text=speech_text, lang=self.lang).save(str(path))
            if path.stat().st_size < 100:
                raise RuntimeError("TTS file too small")
            self.ready.emit(str(path))
        except Exception as exc:
            self.error.emit(str(exc))


class PlaybackWorker(QThread):
    finished_ok = Signal()
    error = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        try:
            import pygame
            import time

            pygame.mixer.init()
            pygame.mixer.music.load(self.path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.05)
            self.finished_ok.emit()
        except Exception as exc:
            self.error.emit(str(exc))


class Pyttsx3Worker(QThread):
    finished_ok = Signal()
    error = Signal(str)

    def __init__(self, text: str):
        super().__init__()
        self.text = _clean_text_for_speech(text)

    def run(self):
        try:
            import pyttsx3

            speech_text = _translate_to_chinese(self.text)
            engine = pyttsx3.init()
            engine.setProperty("rate", 160)
            voices = engine.getProperty("voices")
            for voice in voices:
                name = voice.name.lower()
                vid = voice.id.lower()
                if any(
                    k in name or k in vid
                    for k in ("chinese", "zh-cn", "zh_cn", "huihui", "yaoyao", "kangkang")
                ):
                    engine.setProperty("voice", voice.id)
                    break
            engine.say(speech_text)
            engine.runAndWait()
            self.finished_ok.emit()
        except Exception as exc:
            self.error.emit(str(exc))


class TtsPlayer(QObject):
    speaking_started = Signal()
    speaking_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gen_worker: QThread | None = None
        self._play_worker: PlaybackWorker | None = None
        self._fallback_worker: QThread | None = None
        self._enabled = True
        self._pending_text: str | None = None
        self._fallback_stage = 0
        self._is_speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _set_speaking(self, value: bool) -> None:
        if self._is_speaking == value:
            return
        self._is_speaking = value
        if value:
            self.speaking_started.emit()
        else:
            self.speaking_finished.emit()

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if not value:
            self.stop()

    def speak(self, text: str) -> None:
        if not text.strip():
            if self._is_speaking:
                self._set_speaking(False)
            return
        if not self._enabled:
            return
        self.stop()
        self._pending_text = text
        self._fallback_stage = 0
        self._start_gemini(text)

    def _start_gemini(self, text: str) -> None:
        self._gen_worker = GeminiTtsWorker(text)
        self._gen_worker.ready.connect(self._on_audio_ready)
        self._gen_worker.error.connect(self._on_gemini_error)
        self._gen_worker.finished.connect(lambda: setattr(self, "_gen_worker", None))
        self._gen_worker.start()

    def _on_gemini_error(self, _msg: str) -> None:
        if self._pending_text and self._fallback_stage == 0:
            self._fallback_stage = 1
            self._start_gtts(self._pending_text)

    def _start_gtts(self, text: str) -> None:
        self._gen_worker = GttsWorker(text, lang="zh-CN")
        self._gen_worker.ready.connect(self._on_audio_ready)
        self._gen_worker.error.connect(self._on_gtts_error)
        self._gen_worker.finished.connect(lambda: setattr(self, "_gen_worker", None))
        self._gen_worker.start()

    def _on_gtts_error(self, _msg: str) -> None:
        if self._pending_text and self._fallback_stage == 1:
            self._fallback_stage = 2
            self._use_pyttsx3(self._pending_text)

    def _on_audio_ready(self, path: str) -> None:
        self._set_speaking(True)
        self._play_worker = PlaybackWorker(path)
        self._play_worker.finished_ok.connect(self._on_playback_done)
        self._play_worker.error.connect(self._on_play_error)
        self._play_worker.finished.connect(lambda: setattr(self, "_play_worker", None))
        self._play_worker.start()

    def _on_playback_done(self) -> None:
        self._set_speaking(False)
        self._pending_text = None

    def _on_play_error(self, _msg: str) -> None:
        self._set_speaking(False)
        if self._pending_text and self._fallback_stage < 2:
            if self._fallback_stage == 0:
                self._fallback_stage = 1
                self._start_gtts(self._pending_text)
            else:
                self._use_pyttsx3(self._pending_text)

    def _use_pyttsx3(self, text: str) -> None:
        self._set_speaking(True)
        self._fallback_worker = Pyttsx3Worker(text)
        self._fallback_worker.finished_ok.connect(self._on_playback_done)
        self._fallback_worker.error.connect(lambda _: self._set_speaking(False))
        self._fallback_worker.finished.connect(lambda: setattr(self, "_fallback_worker", None))
        self._fallback_worker.start()

    def stop(self) -> None:
        was_speaking = self._is_speaking
        try:
            import pygame

            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:
            pass

        for worker in (self._gen_worker, self._play_worker, self._fallback_worker):
            if worker and worker.isRunning():
                worker.quit()
                worker.wait(500)

        self._gen_worker = None
        self._play_worker = None
        self._fallback_worker = None
        self._pending_text = None
        self._fallback_stage = 0
        if was_speaking:
            self._set_speaking(False)
