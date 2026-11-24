"""Custom provider boundaries: persistence, quota ownership and wire protocol."""
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import OpenAI
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.api.settings import router
from app.db import Base, get_db
from app.models import User, UserLlmSetting
from app.services.billing import uses_platform_key
from app.services.llm.client import OpenAiLlm
from app.services.llm.manager import decrypt_key, resolve_llm_config


@pytest.fixture
def custom_world():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(username="custom-user", password_hash="test", platform_quota=0)
        db.add(user)
        db.commit()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user] = lambda: user
        with TestClient(app) as client:
            yield client, db, user
    engine.dispose()


@pytest.mark.parametrize("key", ["", "test-custom-key"])
def test_save_reload_resolve_and_quota(custom_world, key):
    client, db, user = custom_world
    model = "local/" + "m" * 80  # Existing model column is only 64 chars.
    response = client.put("/api/settings/llm", json={
        "provider": "custom", "custom_model": model, "api_key": key,
        "custom_base_url": "http://localhost:11434/v1/chat/completions/",
    })
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["use_default"] is False
    assert saved["model"] == model
    assert saved["custom_base_url"] == "http://localhost:11434/v1"
    assert "api_key" not in saved
    assert client.get("/api/settings/llm").json() == saved
    setting = db.scalar(select(UserLlmSetting))
    assert decrypt_key(setting.api_key_encrypted) == key
    if key:
        assert setting.api_key_encrypted != key
    assert uses_platform_key(db, user.id) is False
    cfg = resolve_llm_config(setting.provider, setting.model,
                             setting.api_key_encrypted, bool(setting.is_default),
                             setting.custom_base_url, setting.custom_model)
    assert cfg["model"] == model
    assert cfg["api_key"] == key
    # Admin switching a custom user back to platform config must also work.
    setting.is_default = 1
    db.commit()
    assert uses_platform_key(db, user.id) is True
    assert resolve_llm_config("custom", model, "", True)["provider"] == "deepseek"


@pytest.mark.parametrize("url", ["", "ftp://example.com", "https://user:pass@example.com"])
def test_invalid_url_does_not_save(custom_world, url):
    client, db, _ = custom_world
    response = client.put("/api/settings/llm", json={
        "provider": "custom", "custom_model": "local-model", "custom_base_url": url,
    })
    assert response.status_code == 400
    assert db.scalar(select(UserLlmSetting)) is None


def test_keyless_custom_request_uses_custom_endpoint(monkeypatch):
    requests = []
    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={
            "id": "test", "object": "chat.completion", "created": 0, "model": "local",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                         "finish_reason": "stop"}],
        })
    from app.services.llm import client as client_module
    clients = []
    def make_client(**kwargs):
        client = OpenAI(**kwargs, http_client=httpx.Client(transport=httpx.MockTransport(respond)))
        clients.append(client)
        return client
    monkeypatch.setattr(client_module, "OpenAI", make_client)
    try:
        llm = OpenAiLlm(provider="custom", model="local",
                       base_url="http://local.test/v1", api_key="")
        assert llm.chat_text("system", "hello") == "ok"
        assert str(requests[0].url) == "http://local.test/v1/chat/completions"
        assert llm._used_platform_key is False
    finally:
        for client in clients:
            client.close()
