"""Shared pytest fixtures. Sets a temporary data directory before importing the backend."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Never touch the real data/ directory or real provider keys during tests.
_TEMP_DATA = tempfile.mkdtemp(prefix="jarvis-test-data-")
os.environ["JARVIS_DATA_DIR"] = _TEMP_DATA
for _key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OLLAMA_API_KEY"):
    os.environ.pop(_key, None)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def ctx(client):
    return client.app.state.ctx


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TEMP_DATA, ignore_errors=True)
