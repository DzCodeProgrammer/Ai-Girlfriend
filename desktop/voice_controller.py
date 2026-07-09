import logging
import queue
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, QThread, Signal

from desktop.stt_service import SttWorker

logger = logging.getLogger("luna.voice")

SAMPLE_RATE = 16000
CHANNELS = 1
BLOCK_SIZE = 800
SILENCE_SECONDS = 0.9
MIN_SPEECH_SECONDS = 0.35
MAX_SPEECH_SECONDS = 20.0
CALIBRATE_SECONDS = 0.8


def _rms(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)) / 32768.0)


def _save_wav(frames: list[np.ndarray], path: Path) -> None:
    audio = np.concatenate(frames) if frames else np.array([], dtype=np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())


class VadListenWorker(QThread):
    """Hands-free mic: capture via callback queue, VAD logic in this QThread."""

    level = Signal(float)
    speech_ready = Signal(str)
    speech_detected = Signal()
    too_short = Signal()
    calibrated = Signal(float)
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self._running = False
        self._audio_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)
        self._start_threshold = 0.007
        self._continue_threshold = 0.005

    def stop(self):
        self._running = False

    def _audio_callback(self, indata, _frames, _time_info, status):
        if not self._running:
            return
        if status:
            logger.warning("audio status: %s", status)
        flat = indata[:, 0].copy() if indata.ndim > 1 else indata.reshape(-1).copy()
        try:
            self._audio_q.put_nowait(flat)
        except queue.Full:
            pass

    def _next_chunk(self, stream: sd.InputStream, timeout: float = 0.3) -> np.ndarray | None:
        try:
            return self._audio_q.get(timeout=timeout)
        except queue.Empty:
            if not self._running:
                return None
            try:
                data, _ = stream.read(BLOCK_SIZE)
                return data.reshape(-1).copy()
            except Exception:
                return None

    def _calibrate(self, stream: sd.InputStream) -> None:
        levels: list[float] = []
        end = time.time() + CALIBRATE_SECONDS
        while self._running and time.time() < end:
            chunk = self._next_chunk(stream, timeout=0.15)
            if chunk is None:
                continue
            level = _rms(chunk)
            self.level.emit(level)
            levels.append(level)

        if levels:
            noise = float(np.percentile(levels, 20))
            noise = max(0.002, noise)
        else:
            noise = 0.004

        self._start_threshold = min(0.018, max(0.006, noise * 2.2 + 0.003))
        self._continue_threshold = min(0.012, max(0.004, noise * 1.5 + 0.002))
        logger.info(
            "VAD calibrated noise=%.4f start=%.4f cont=%.4f",
            noise,
            self._start_threshold,
            self._continue_threshold,
        )
        self.calibrated.emit(self._start_threshold)

    def _listen_loop(self, stream: sd.InputStream) -> None:
        frames: list[np.ndarray] = []
        in_speech = False
        silence_time = 0.0
        speech_time = 0.0
        chunk_dur = BLOCK_SIZE / SAMPLE_RATE
        idle_time = 0.0

        while self._running:
            chunk = self._next_chunk(stream)
            if chunk is None:
                continue

            level = _rms(chunk)
            self.level.emit(level)
            threshold = self._continue_threshold if in_speech else self._start_threshold

            if level > threshold:
                idle_time = 0.0
                if not in_speech:
                    in_speech = True
                    self.speech_detected.emit()
                silence_time = 0.0
                frames.append(chunk)
                speech_time += chunk_dur
            elif in_speech:
                frames.append(chunk)
                silence_time += chunk_dur
                speech_time += chunk_dur
                if silence_time >= SILENCE_SECONDS or speech_time >= MAX_SPEECH_SECONDS:
                    self._finalize(frames, speech_time)
                    frames = []
                    in_speech = False
                    silence_time = 0.0
                    speech_time = 0.0
            else:
                idle_time += chunk_dur
                if idle_time > 12.0:
                    self._start_threshold = max(0.005, self._start_threshold * 0.85)
                    self._continue_threshold = max(0.004, self._continue_threshold * 0.85)
                    idle_time = 0.0
                    logger.info(
                        "VAD lowered thresholds start=%.4f cont=%.4f",
                        self._start_threshold,
                        self._continue_threshold,
                    )

    def _finalize(self, frames: list[np.ndarray], speech_time: float) -> None:
        if speech_time >= MIN_SPEECH_SECONDS:
            path = Path(tempfile.gettempdir()) / f"luna_vad_{time.time_ns()}.wav"
            _save_wav(frames, path)
            logger.info("VAD utterance %.2fs -> %s", speech_time, path)
            self.speech_ready.emit(str(path))
        else:
            logger.info("VAD utterance too short %.2fs", speech_time)
            self.too_short.emit()

    def run(self):
        self._running = True
        self._audio_q = queue.Queue(maxsize=400)
        stream = None
        try:
            dev = sd.query_devices(kind="input")
            logger.info("Input device: %s", dev.get("name", "unknown"))
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=BLOCK_SIZE,
                callback=self._audio_callback,
            )
            stream.start()
            self._calibrate(stream)
            self._listen_loop(stream)
        except Exception as exc:
            logger.exception("VAD worker failed")
            self.error.emit(str(exc))
        finally:
            self._running = False
            if stream is not None:
                stream.stop()
                stream.close()


class VoiceController(QObject):
    state_changed = Signal(str)
    level_changed = Signal(float)
    transcribed = Signal(str)
    status_message = Signal(str)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._recorder = None
        self._stt_worker: SttWorker | None = None
        self._vad_worker: VadListenWorker | None = None
        self._voice_mode = False
        self._state = "idle"
        self._import_recorder()

    def _import_recorder(self):
        from desktop.audio_recorder import AudioRecorder

        self._recorder = AudioRecorder()

    @property
    def voice_mode(self) -> bool:
        return self._voice_mode

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        self._state = state
        self.state_changed.emit(state)

    def _pause_vad(self) -> None:
        worker = self._vad_worker
        self._vad_worker = None
        if worker and worker.isRunning():
            worker.stop()
            worker.wait(3000)

    def _resume_vad(self) -> None:
        if not self._voice_mode:
            return
        if self._state in ("transcribing", "waiting", "speaking"):
            return
        self._start_vad()

    def start_ptt(self) -> None:
        if self._state in ("transcribing", "waiting"):
            return
        self._pause_vad()
        self._recorder.start()
        self.set_state("recording")

    def stop_ptt(self) -> None:
        if self._state != "recording":
            return
        wav_path = self._recorder.stop()
        if wav_path:
            self._transcribe(wav_path)
        else:
            self.status_message.emit("No audio — coba lagi")
            self.set_state("idle")
            self._resume_vad()

    def start_voice_mode(self) -> None:
        self._voice_mode = True
        self.status_message.emit("Calibrating mic... (diam sebentar)")
        self._start_vad()

    def stop_voice_mode(self) -> None:
        self._voice_mode = False
        self._pause_vad()
        if self._recorder.is_recording:
            self._recorder.stop()
        self.set_state("idle")

    def _start_vad(self) -> None:
        if self._vad_worker and self._vad_worker.isRunning():
            return
        self._vad_worker = VadListenWorker()
        self._vad_worker.level.connect(self.level_changed.emit)
        self._vad_worker.speech_detected.connect(self._on_speech_detected)
        self._vad_worker.speech_ready.connect(self._on_vad_speech)
        self._vad_worker.too_short.connect(self._on_too_short)
        self._vad_worker.calibrated.connect(self._on_calibrated)
        self._vad_worker.error.connect(self._on_error)
        self._vad_worker.start()
        self.set_state("listening")

    def _on_calibrated(self, threshold: float) -> None:
        self.status_message.emit(f"Listening... (bicara sekarang, thr={threshold:.3f})")

    def _on_speech_detected(self) -> None:
        if self._state == "listening":
            self.status_message.emit("Dengerin kamu... lanjut bicara")

    def _on_too_short(self) -> None:
        self.status_message.emit("Terlalu pendek — bicara 1-2 detik lalu diam")

    def _on_vad_speech(self, wav_path: str) -> None:
        if not self._voice_mode:
            return
        if self._state in ("transcribing", "waiting", "speaking"):
            return
        self._pause_vad()
        self._transcribe(wav_path)

    def _transcribe(self, wav_path: str) -> None:
        self.set_state("transcribing")
        self.status_message.emit("Memahami suara kamu...")
        self._stt_worker = SttWorker(wav_path)
        self._stt_worker.finished_text.connect(self._on_transcribed)
        self._stt_worker.error.connect(self._on_stt_error)
        self._stt_worker.finished.connect(lambda: setattr(self, "_stt_worker", None))
        self._stt_worker.start()

    def _on_transcribed(self, text: str) -> None:
        self.status_message.emit(f'Kamu bilang: "{text[:60]}"')
        self.transcribed.emit(text)

    def _on_stt_error(self, msg: str) -> None:
        self.error.emit(msg)
        self.status_message.emit(msg[:100])
        logger.error("STT error: %s", msg)
        if self._voice_mode:
            self.set_state("listening")
            self._resume_vad()
        else:
            self.set_state("idle")

    def _on_error(self, msg: str) -> None:
        self.error.emit(msg)
        self.status_message.emit(f"Mic error: {msg[:60]}")
        logger.error("Mic error: %s", msg)
        if self._voice_mode:
            self._resume_vad()

    def on_luna_speaking(self) -> None:
        self._pause_vad()
        self.set_state("speaking")

    def on_luna_done(self) -> None:
        if self._voice_mode:
            self.set_state("listening")
            self.status_message.emit("Listening...")
            self._resume_vad()
        else:
            self.set_state("idle")

    def on_response_waiting(self) -> None:
        self._pause_vad()
        self.set_state("waiting")
        self.status_message.emit("Luna mikir...")
