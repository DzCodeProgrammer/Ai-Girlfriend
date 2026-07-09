"""Test VAD + STT pipeline. Run: python scripts/test_voice_pipeline.py"""
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desktop.stt_service import SttWorker
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

SAMPLE_RATE = 16000
CHANNELS = 1
BLOCK = 1600


def rms(audio):
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)) / 32768.0)


def record_until_silence(seconds_max=8):
    print("Speak now (auto-stop after silence)...")
    frames = []
    speech_started = False
    silence = 0.0
    speech_time = 0.0
    threshold = 0.008
    chunk_dur = BLOCK / SAMPLE_RATE

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="int16", blocksize=BLOCK):
        start = time.time()
        while time.time() - start < seconds_max:
            chunk, _ = sd.rec(BLOCK, samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="int16")
            sd.wait()
            flat = chunk.reshape(-1)
            level = rms(flat)
            print(f"  level={level:.4f} thr={threshold:.4f}", end="\r")
            if level > threshold:
                speech_started = True
                silence = 0.0
                frames.append(flat)
                speech_time += chunk_dur
            elif speech_started:
                frames.append(flat)
                silence += chunk_dur
                if silence >= 1.0:
                    break
    print()
    if speech_time < 0.3:
        print("FAIL: speech too short")
        return None
    path = Path(tempfile.gettempdir()) / "luna_test_voice.wav"
    audio = np.concatenate(frames)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio.tobytes())
    print(f"OK recorded {speech_time:.1f}s -> {path}")
    return str(path)


def test_stt(wav_path):
    app = QCoreApplication.instance() or QCoreApplication(sys.argv)
    loop = QEventLoop()
    result = {"text": None, "error": None}

    worker = SttWorker(wav_path)
    worker.finished_text.connect(lambda t: (result.update({"text": t}), loop.quit()))
    worker.error.connect(lambda e: (result.update({"error": e}), loop.quit()))
    worker.start()
    QTimer.singleShot(90000, loop.quit)
    loop.exec()
    worker.wait()

    if result["error"]:
        print(f"STT FAIL: {result['error']}")
        return False
    print(f"STT OK: {result['text']}")
    return True


def main():
    wav = record_until_silence()
    if not wav:
        sys.exit(1)
    ok = test_stt(wav)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
