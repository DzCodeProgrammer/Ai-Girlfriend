import tempfile
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"


def rms_level(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    samples = audio.astype(np.float32)
    return float(np.sqrt(np.mean(samples**2)) / 32768.0)


def save_wav(frames: list[np.ndarray], path: str | Path) -> str:
    audio = np.concatenate(frames) if frames else np.array([], dtype=np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    return str(path)


class AudioRecorder:
    def __init__(self):
        self._stream: sd.InputStream | None = None
        self._frames: list[np.ndarray] = []
        self._recording = False

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> None:
        if self._recording:
            return
        self._frames = []
        self._recording = True

        def callback(indata, _frames_count, _time, status):
            if status:
                pass
            if self._recording:
                self._frames.append(indata.copy().reshape(-1))

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype=DTYPE,
            callback=callback,
            blocksize=1024,
        )
        self._stream.start()

    def stop(self) -> str | None:
        if not self._recording:
            return None
        self._recording = False
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if not self._frames:
            return None
        path = Path(tempfile.gettempdir()) / f"luna_rec_{id(self)}.wav"
        return save_wav(self._frames, path)

    def read_chunk(self, duration_ms: int = 100) -> tuple[np.ndarray, float]:
        samples = int(SAMPLE_RATE * duration_ms / 1000)
        chunk = sd.rec(samples, samplerate=SAMPLE_RATE, channels=CHANNELS, dtype=DTYPE)
        sd.wait()
        flat = chunk.reshape(-1)
        return flat, rms_level(flat)
