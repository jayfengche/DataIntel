"""ASGI entrypoint for uvicorn."""

from backend.app.main import app

__all__ = ["app"]
