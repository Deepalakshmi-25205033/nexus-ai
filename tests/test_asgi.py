"""The ASGI entry point used for deployment serves the Streamlit dashboard."""

import importlib

import streamlit as st
from starlette.testclient import TestClient


def test_asgi_entrypoint_serves_dashboard():
    module = importlib.import_module("asgi")
    assert isinstance(module.app, st.App)
    with TestClient(module.app) as client:
        assert client.get("/_stcore/health").text == "ok"
        page = client.get("/")
        assert page.status_code == 200
        assert "<div id=\"root\">" in page.text or "root" in page.text
