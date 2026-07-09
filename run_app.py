import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx

from backend.config import settings


def wait_for_backend(timeout: float = 30.0) -> bool:
    url = f"http://{settings.backend_host}:{settings.backend_port}/health"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = httpx.get(url, timeout=2.0)
            if resp.status_code == 200:
                return True
        except httpx.RequestError:
            pass
        time.sleep(0.5)
    return False


def main():
    backend = subprocess.Popen(
        [sys.executable, str(ROOT / "run_backend.py")],
        cwd=str(ROOT),
    )
    try:
        if not wait_for_backend():
            print("Backend failed to start.")
            backend.terminate()
            sys.exit(1)

        from desktop.main import main as run_desktop

        run_desktop()
    finally:
        backend.terminate()
        backend.wait(timeout=5)


if __name__ == "__main__":
    main()
