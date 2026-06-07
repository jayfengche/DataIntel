"""Load environment before any config reads."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_ROOT / ".env", override=False)


def ensure_env_loaded() -> None:
    """Idempotent env bootstrap."""
    load_dotenv(_ROOT / ".env", override=False)


def ensure_fresh_modules() -> None:
    """Reload storage-related modules so Streamlit picks up latest code."""
    from backend.storage import database as db_module

    if "backend.storage.database" in sys.modules:
        importlib.reload(db_module)
    from backend.services import session_service as session_module

    if "backend.services.session_service" in sys.modules:
        importlib.reload(session_module)
    from backend.services import analysis_service as analysis_module

    if "backend.services.analysis_service" in sys.modules:
        importlib.reload(analysis_module)
    from backend.services import chat_service as chat_module

    if "backend.services.chat_service" in sys.modules:
        importlib.reload(chat_module)
    from backend.llm import llm_service as llm_module

    if "backend.llm.llm_service" in sys.modules:
        importlib.reload(llm_module)
    from backend.orchestrator import orchestrator as orchestrator_module

    if "backend.orchestrator.orchestrator" in sys.modules:
        importlib.reload(orchestrator_module)
    db_module.reset_storage()
