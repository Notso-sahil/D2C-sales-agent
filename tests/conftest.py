"""Shared pytest fixtures for async testing of FastAPI and LangGraph workflows."""

import pytest
import pytest_asyncio
import httpx
from app.main import app
from app.services.meta_messaging import dispatcher
from app.services.redis_store import state_store
from app.services.vector_catalog import catalog_store


@pytest_asyncio.fixture(autouse=True)
async def reset_mock_state():
    """Clear in-memory state before each test execution."""
    state_store._memory_sessions.clear()
    state_store._abandoned_registry.clear()
    dispatcher.clear_sent_messages()
    catalog_store._init_memory_store()
    yield
    state_store._memory_sessions.clear()
    dispatcher.clear_sent_messages()


@pytest_asyncio.fixture
async def async_client():
    """Asynchronous HTTP test client for FastAPI."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
