from __future__ import annotations

import os
import sys

import uvicorn

from app.logger import setup_logging


def main() -> None:
    has_console = sys.stdout is not None and sys.stderr is not None
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    setup_logging()
    run_kwargs = {
        "host": "127.0.0.1",
        "port": 8765,
        "reload": False,
        "log_level": "info",
    }
    if not has_console:
        run_kwargs["log_config"] = None

    uvicorn.run("app.web_app:app", **run_kwargs)


if __name__ == "__main__":
    main()
