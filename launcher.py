from __future__ import annotations

import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8765
CONSOLE_URL = f"http://{HOST}:{PORT}"


def is_port_open(host: str = HOST, port: int = PORT, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> None:
    if not is_port_open():
        python_exe = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
        if not python_exe.exists():
            python_exe = Path(sys.executable)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [str(python_exe), "main.py"],
            cwd=str(BASE_DIR),
            creationflags=creationflags,
            close_fds=True,
        )

        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if is_port_open():
                break
            time.sleep(0.3)

    webbrowser.open(CONSOLE_URL)


if __name__ == "__main__":
    main()
