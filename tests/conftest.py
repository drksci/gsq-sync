"""Shared fixtures for all gsq-sync tests."""

from __future__ import annotations

import os
import pytest


# Make asyncio the anyio backend for all async tests.
@pytest.fixture(scope="session")
def anyio_backend():
    return "asyncio"


# Silence sounds for the entire test run.
@pytest.fixture(autouse=True)
def mute_sounds(monkeypatch):
    monkeypatch.setenv("GSQ_SYNC_MUTE", "1")
