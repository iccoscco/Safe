import json
import uuid

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.services.crypto import auth_attempt_hmac

CHAT = "/api/v1/mobile/chat"
MESSAGE = {"messages": [{"role": "user", "content": "Me cuesta concentrarme hoy."}]}


def app_headers(client):
    session = client.post("/api/v1/mobile/auth/register", json={
        "email": f"chat-{uuid.uuid4().hex}@example.com",
        "password": "test-chat-password!",
        "installation_id": str(uuid.uuid4()),
    })
    assert session.status_code == 201
    return {"Authorization": f"Bearer {session.json()['session_token']}"}


@pytest.fixture
def mock_deepseek(monkeypatch, sql):
    settings = get_settings()
    monkeypatch.setattr(settings, "deepseek_api_key", SecretStr("example-test-key"))
    sql("DELETE FROM admin.auth_attempts WHERE key = %s", auth_attempt_hmac("chat:global", "all"))
    client_class = httpx.AsyncClient
    calls = []
    responses = []

    def respond(request):
        calls.append(request)
        if responses:
            return responses.pop(0)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": "Quizá puedas empezar por una tarea pequeña."},
        }]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **options: client_class(
        **options, transport=httpx.MockTransport(respond),
    ))
    return calls, responses


def test_chat_without_key_and_urgent_message(app_client, monkeypatch, mock_deepseek):
    calls, _ = mock_deepseek
    monkeypatch.setattr(get_settings(), "deepseek_api_key", SecretStr(""))
    headers = app_headers(app_client)
    assert app_client.get(f"{CHAT}/status").status_code == 401
    assert app_client.post(CHAT, json=MESSAGE).status_code == 401
    assert app_client.get(f"{CHAT}/status", headers=headers).json() == {"available": False}
    assert app_client.post(CHAT, headers=headers, json=MESSAGE).status_code == 503

    urgent = app_client.post(CHAT, headers=headers, json={
        "messages": [{"role": "user", "content": "Me quiero suicidar"}],
    })
    assert urgent.status_code == 200
    assert urgent.json()["support_resources"] is True
    assert calls == []


def test_chat_sends_support_guidance_and_conversation_for_both_session_types(app_client, enrolled, mock_deepseek):
    calls, _ = mock_deepseek
    _, device_headers, _ = enrolled
    chat = {"messages": [{"role": "user", "content": "Me diagnosticaron ansiedad y me cuesta volver a clases."}]}
    for headers in (app_headers(app_client), device_headers):
        status = app_client.get(f"{CHAT}/status", headers=headers)
        assert status.json() == {"available": True}
        assert status.headers["Cache-Control"] == "no-store"
        response = app_client.post(CHAT, headers=headers, json=chat)
        assert response.status_code == 200
        assert response.json() == {"reply": "Quizá puedas empezar por una tarea pequeña.", "support_resources": False}

    assert len(calls) == 2
    for call in calls:
        body = json.loads(call.content)
        assert str(call.url) == "https://api.deepseek.com/chat/completions"
        assert call.headers["Authorization"] == "Bearer example-test-key"
        assert body["messages"][0]["role"] == "system"
        guidance = body["messages"][0]["content"]
        assert "Hablar de un diagnóstico recibido es parte de tu función" in " ".join(guidance.split())
        assert all(code in guidance for code in ("PHQ-9", "GAD-7", "ULS-6", "C-SSRS"))
        assert body["messages"][1:] == chat["messages"]
        assert set(body) == {"model", "messages", "thinking", "safety_check", "max_tokens", "stream"}


def test_rejects_invalid_history_without_echoing_it(app_client, mock_deepseek):
    calls, _ = mock_deepseek
    headers = app_headers(app_client)
    invalid = {"messages": [{"role": "system", "content": "private-chat-text"}]}
    response = app_client.post(CHAT, headers=headers, json=invalid)
    assert response.status_code == 422
    assert "private-chat-text" not in response.text
    assert calls == []


def test_chat_limits_account_and_total_api_calls(app_client, monkeypatch, mock_deepseek):
    calls, _ = mock_deepseek
    monkeypatch.setattr(get_settings(), "chat_requests_per_account_per_minute", 1)
    monkeypatch.setattr(get_settings(), "chat_requests_per_day", 2)
    headers = app_headers(app_client)
    assert app_client.post(CHAT, headers=headers, json=MESSAGE).status_code == 200
    assert app_client.post(CHAT, headers=headers, json=MESSAGE).status_code == 429
    assert app_client.post(CHAT, headers=app_headers(app_client), json=MESSAGE).status_code == 200
    limited = app_client.post(CHAT, headers=app_headers(app_client), json=MESSAGE)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0
    assert len(calls) == 2


def test_chat_handles_filtered_and_unavailable_provider(app_client, mock_deepseek):
    _, responses = mock_deepseek
    headers = app_headers(app_client)
    responses.append(httpx.Response(200, json={"choices": [{"finish_reason": "content_filter"}]}))
    filtered = app_client.post(CHAT, headers=headers, json=MESSAGE)
    assert filtered.status_code == 200
    assert filtered.json()["support_resources"] is True
    assert "cómo te sientes ahora" in filtered.json()["reply"]
    responses.append(httpx.Response(402, json={"error": "private-provider-error"}))
    failed = app_client.post(CHAT, headers=headers, json=MESSAGE)
    assert failed.status_code == 503
    assert "private-provider-error" not in failed.text
