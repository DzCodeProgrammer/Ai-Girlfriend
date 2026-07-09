"""Test microphone recording - run: python scripts/test_mic.py"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desktop.audio_recorder import AudioRecorder
import time


def main():
    print("Recording 3 seconds... speak now!")
    rec = AudioRecorder()
    rec.start()
    time.sleep(3)
    path = rec.stop()
    if path:
        print(f"OK - saved: {path}")
    else:
        print("FAILED - no audio captured")
        sys.exit(1)


if __name__ == "__main__":
    main()
