"""Test Gemini TTS - run: python scripts/test_tts.py"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desktop.tts_player import GeminiTtsWorker


def main():
    print("Testing Gemini TTS...")
    worker = GeminiTtsWorker("Hello, this is Luna. I'm glad to meet you.")
    try:
        path = worker._generate()
        print(f"OK - audio saved: {path}")
    except Exception as exc:
        print(f"FAILED: {exc}")
        sys.exit(1)

    try:
        import pygame

        pygame.mixer.init()
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        print("Playing audio...")
        while pygame.mixer.music.get_busy():
            time.sleep(0.1)
        print("Done! If you heard Luna, TTS works.")
    except Exception as exc:
        print(f"Playback failed: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
