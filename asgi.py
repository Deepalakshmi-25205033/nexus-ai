"""ASGI entry point that serves the unchanged Streamlit dashboard (app.py).

Vercel's Python runtime loads the top-level ``app`` variable from an ASGI/WSGI
module (configured in pyproject.toml under ``[tool.vercel]``). ``st.App`` is
Streamlit's official ASGI application; it runs app.py exactly as
``streamlit run app.py`` does, including the WebSocket stream the UI needs.

Local production-style run:  uvicorn asgi:app --port 8501
"""

import os
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent

if os.environ.get("VERCEL"):
    # Vercel's deployment filesystem is read-only except for /tmp.
    os.environ.setdefault("NEXUS_DB_PATH", "/tmp/nexus_synthetic.db")
    os.environ.setdefault("STREAMLIT_SERVER_FILE_WATCHER_TYPE", "none")

app = st.App(str(PROJECT_ROOT / "app.py"))
