"""Launch DataIntel Streamlit demo entrypoint."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import backend.bootstrap  # noqa: F401


def main() -> None:
    app_path = Path(__file__).parent / "backend" / "ui" / "streamlit_app.py"
    subprocess.run(
        [sys.executable, "-m", "streamlit", "run", str(app_path), "--server.port=8501"],
        check=True,
    )


if __name__ == "__main__":
    main()
