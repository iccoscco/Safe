import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.services.chat import screen_latest_message
from app.services.crypto import auth_attempt_hmac

CHAT = "/api/v1/mobile/chat"
MESSAGE = {"messages": [{"role": "user", "content": "Me cuesta concentrarme hoy."}]}


def user_message(text, *, share=False):
    request = {"messages": [{"role": "user", "content": text}]}
    if share:
        request["share_study_alerts"] = True
    return request


def chat_alerts(client, headers, code):
    page = client.get("/api/v1/alerts/page?state=all&size=100", headers=headers)
    assert page.status_code == 200
    return [alert for alert in page.json()["items"] if alert["participant_code"] == code
            and alert["source_type"] == "chat"]


def completion(risk="none", reply="Quizá puedas empezar por una tarea pequeña."):
    return httpx.Response(200, json={"choices": [{
        "finish_reason": "stop", "message": {"content": json.dumps({"risk": risk, "reply": reply})},
    }]})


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
        return completion()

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
    assert app_client.get(f"{CHAT}/status", headers=headers).json() == {
        "available": False, "support_available": True, "history_available": True,
    }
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
    for headers, persistent in ((app_headers(app_client), True), (device_headers, False)):
        status = app_client.get(f"{CHAT}/status", headers=headers)
        assert status.json() == {"available": True, "support_available": True, "history_available": persistent}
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
        assert body["response_format"] == {"type": "json_object"}
        assert body["tool_choice"] == "none"
        assert "me voy a desvivir" in guidance
        assert set(body) == {"model", "messages", "thinking", "safety_check", "tool_choice", "max_tokens", "stream",
                             "response_format"}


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


def test_chat_handles_filtered_and_unavailable_provider(app_client, mock_deepseek, caplog):
    _, responses = mock_deepseek
    headers = app_headers(app_client)
    responses.append(httpx.Response(200, json={"choices": [{"finish_reason": "content_filter"}]}))
    filtered = app_client.post(CHAT, headers=headers, json=MESSAGE)
    assert filtered.status_code == 200
    assert filtered.json()["support_resources"] is True
    assert "cómo te sientes ahora" in filtered.json()["reply"]
    responses.append(httpx.Response(400, json={"error": {"message": "content exists risk"}}))
    filtered_input = app_client.post(CHAT, headers=headers, json=MESSAGE)
    assert filtered_input.status_code == 200 and filtered_input.json()["support_resources"]
    responses.append(httpx.Response(400, json={"error": {"message": "Invalid tool_choice: private-provider-error"}}))
    history = app_client.get(f"{CHAT}/history", headers=headers).json()
    failed = app_client.post(f"{CHAT}/turns", headers=headers, json={
        "content": MESSAGE["messages"][0]["content"], "client_id": str(uuid.uuid4()),
        "generation": history["generation"],
    })
    assert failed.status_code == 200
    assert failed.json()["support_resources"] and failed.json()["saved"]
    assert "dificultades" in failed.json()["reply"]
    assert "tool_choice" in caplog.text
    assert "private-provider-error" not in failed.text + caplog.text


@pytest.mark.parametrize(("message", "signal"), [
    ("Ya no quiero vivir", "self_risk"),
    ("Me quiero suicidar", "self_risk"),
    ("Me voy a desvivir", "self_risk"),
    ("No me quiero suicidar, pero quiero morir", "self_risk"),
    ("¿Y si me muero??", "unclear"),
    ("¿Cómo sé si me quiero suicidar?", "unclear"),
    ("No me quiero suicidar", "none"),
    ("Mi amiga dijo «me quiero suicidar»", "none"),
    ("Quiero morir de risa", "none"),
    ("Ya no quiero vivir más en esta casa", "none"),
    ("¿Y si me muero durante la operación?", "none"),
])
def test_local_safety_distinguishes_own_risk(message, signal):
    assert screen_latest_message(message) == signal


def test_chat_privacy_and_alert_deduplication(app_client, enrolled, staff_tokens, sql, monkeypatch, mock_deepseek):
    code, device_headers, _ = enrolled
    calls, _ = mock_deepseek
    monkeypatch.setattr(get_settings(), "deepseek_api_key", SecretStr(""))
    spoken = "Ya no quiero vivir. Texto privado de la prueba."

    no_consent = app_client.post(CHAT, headers=device_headers, json=user_message(spoken))
    assert no_consent.status_code == 200 and no_consent.json()["support_resources"]
    assert chat_alerts(app_client, staff_tokens["clinician"], code) == []

    report = app_client.post(CHAT, headers=device_headers, json=user_message(spoken, share=True))
    assert report.status_code == 200
    assert "Hay un aviso" in report.json()["reply"]
    retry = app_client.post(CHAT, headers=device_headers, json=user_message("Me voy a desvivir", share=True))
    assert retry.status_code == 200 and retry.json()["support_resources"]

    alerts = chat_alerts(app_client, staff_tokens["clinician"], code)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "high" and alerts[0]["rule_code"] == "chat_self_harm"
    assert alerts[0]["status"] == "open"
    assert set(alerts[0]["detail"]) == {"action", "risk_level"}
    assert spoken not in str(alerts)
    assert app_client.get("/api/v1/alerts/page", headers=staff_tokens["researcher"]).status_code == 403
    assert not calls

    sql("UPDATE core.alerts SET created_at = now() - interval '16 minutes' WHERE id = %s", alerts[0]["id"])
    assert app_client.post(CHAT, headers=device_headers, json=user_message(spoken, share=True)).status_code == 200
    assert len(chat_alerts(app_client, staff_tokens["admin"], code)) == 2


def test_personal_chat_offers_help_and_study_without_registering_alert(app_client, sql, mock_deepseek):
    calls, _ = mock_deepseek
    prior = sql("SELECT count(*) FROM core.alerts WHERE source_type = 'chat'")
    response = app_client.post(CHAT, headers=app_headers(app_client),
                               json=user_message("Me quiero suicidar", share=True))
    assert response.status_code == 200
    body = response.json()
    assert body["support_resources"] and body["offer_study_request"]
    assert body["reply"].index("emergencia") < body["reply"].index("solicitar participar")
    assert sql("SELECT count(*) FROM core.alerts WHERE source_type = 'chat'") == prior
    assert not calls


def test_ambiguous_chat_clarifies_and_waits_for_confirmation(app_client, enrolled, staff_tokens, mock_deepseek):
    code, headers, _ = enrolled
    calls, _ = mock_deepseek
    request = user_message("¿Y si me muero?", share=True)
    first = app_client.post(CHAT, headers=headers, json=request)
    assert first.status_code == 200
    assert first.json()["support_resources"]
    assert "¿Estás pensando en quitarte la vida" in first.json()["reply"]
    assert chat_alerts(app_client, staff_tokens["admin"], code) == []
    request["messages"] += [{"role": "assistant", "content": first.json()["reply"]},
                            {"role": "user", "content": "Sí"}]
    assert app_client.post(CHAT, headers=headers, json=request).status_code == 200
    assert len(chat_alerts(app_client, staff_tokens["admin"], code)) == 1
    assert not calls


def test_chat_alert_from_provider_is_published_without_chat_text(app_client, enrolled, staff_tokens, mock_deepseek):
    code, headers, _ = enrolled
    calls, responses = mock_deepseek
    spoken = "Hoy decidí que ya no estaré aquí para ver mañana."
    responses.append(completion("self_risk", "Texto generado que Safe reemplaza."))
    with app_client.websocket_connect("/ws/dashboard") as ws:
        ws.send_json({"type": "auth", "token": staff_tokens["clinician"]["Authorization"].split()[1]})
        assert ws.receive_json()["type"] == "auth_ok"
        response = app_client.post(CHAT, headers=headers, json=user_message(spoken, share=True))
        assert response.status_code == 200 and response.json()["support_resources"]
        assert "Hay un aviso" in response.json()["reply"]
        event = ws.receive_json()
    assert event["type"] == "alert.created"
    assert event["data"]["source_type"] == "chat" and event["data"]["participant_code"] == code
    assert spoken not in str(event)
    assert len(calls) == 1


def test_safety_reply_survives_failed_alert_storage(app_client, enrolled, monkeypatch):
    from app.api import chat

    async def fail(*args, **kwargs):
        raise SQLAlchemyError("storage failed")

    monkeypatch.setattr(chat, "create_alerts", fail)
    _, headers, _ = enrolled
    response = app_client.post(CHAT, headers=headers, json=user_message("Me quiero suicidar", share=True))
    assert response.status_code == 200 and response.json()["support_resources"]
    assert "no pudo registrarse" in response.json()["reply"]
    assert "emergencia" in response.json()["reply"]


def history(client, headers, suffix=""):
    result = client.get(f"{CHAT}/history{suffix}", headers=headers)
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "no-store"
    return result.json()


def turn(client, headers, generation, content, client_id=None, **options):
    return client.post(f"{CHAT}/turns", headers=headers, json={
        "generation": generation, "content": content, "client_id": client_id or str(uuid.uuid4()), **options,
    })


def test_private_history_reopens_with_same_account_and_uses_server_context(app_client, staff_tokens, sql, mock_deepseek):
    calls, _ = mock_deepseek
    credentials = {
        "email": f"history-{uuid.uuid4().hex}@example.com", "password": "test-chat-password!",
        "installation_id": str(uuid.uuid4()),
    }
    old = app_client.post("/api/v1/mobile/auth/register", json=credentials).json()
    headers = {"Authorization": f"Bearer {old['session_token']}"}
    page = history(app_client, headers)
    assert not page["turns"]

    client_id = str(uuid.uuid4())
    first = "Me gustaría conversar. Mensaje privado de prueba."
    initial = turn(app_client, headers, page["generation"], first, client_id)
    assert initial.status_code == 200 and initial.json()["saved"]
    assert turn(app_client, headers, page["generation"], first, client_id).json() == initial.json()
    assert turn(app_client, headers, page["generation"], "Otro mensaje", client_id).status_code == 409
    assert len(calls) == 1

    assert app_client.post("/api/v1/mobile/auth/logout", headers=headers).status_code == 204
    assert app_client.get(f"{CHAT}/history", headers=headers).status_code == 401
    new = app_client.post("/api/v1/mobile/auth/login",
                          json=credentials | {"installation_id": str(uuid.uuid4())}).json()
    renewed = {"Authorization": f"Bearer {new['session_token']}"}
    restored = history(app_client, renewed)
    assert restored["turns"][0]["content"] == first
    assert restored["turns"][0]["reply"] == initial.json()["reply"]
    assert not history(app_client, app_headers(app_client))["turns"]
    assert app_client.get(f"{CHAT}/history", headers=staff_tokens["admin"]).status_code == 401

    second = turn(app_client, renewed, restored["generation"], "Mañana creo que intentaré eso.")
    assert second.status_code == 200 and second.json()["saved"]
    assert json.loads(calls[1].content)["messages"][1:3] == [
        {"role": "user", "content": first}, {"role": "assistant", "content": initial.json()["reply"]},
    ]
    payload = sql("SELECT payload_enc FROM identity.chat_turns WHERE client_id = %s", client_id)[0][0]
    assert first.encode() not in bytes(payload)
    assert initial.json()["reply"].encode() not in bytes(payload)


def test_study_approval_preserves_history_and_legacy_code_cannot_open_it(app_client, staff_tokens, mock_deepseek):
    contact = f"contact-{uuid.uuid4().hex}@example.com"
    credentials = {
        "email": f"study-history-{uuid.uuid4().hex}@example.com", "password": "test-chat-password!",
        "installation_id": str(uuid.uuid4()),
    }
    initial = app_client.post("/api/v1/mobile/auth/register", json=credentials).json()
    personal = {"Authorization": f"Bearer {initial['session_token']}"}
    page = history(app_client, personal)
    private = "Quiero seguir hablando de mi primera semana en clases."
    assert turn(app_client, personal, page["generation"], private).json()["saved"]
    response = app_client.post("/api/v1/mobile/auth/study-request", headers=personal, json={"contact_email": contact})
    assert response.status_code == 200
    requests = app_client.get("/api/v1/study-requests?size=100", headers=staff_tokens["admin"]).json()["items"]
    application = next(item for item in requests if item["contact_email"] == contact)
    approval = app_client.post(f"/api/v1/study-requests/{application['id']}/approve",
                               headers=staff_tokens["admin"],
                               json={"consent_version": "v1", "consent_confirmed": True})
    assert approval.status_code == 200
    code = approval.json()["code"]
    study_login = app_client.post("/api/v1/mobile/auth/login", json=credentials)
    assert study_login.status_code == 200 and study_login.json()["participant_code"] == code
    study = {"Authorization": f"Bearer {study_login.json()['device_token']}"}
    assert history(app_client, study)["turns"][0]["content"] == private

    enrollment = app_client.post(f"/api/v1/participants/{code}/enrollment-code", headers=staff_tokens["admin"]).json()
    device = app_client.post("/api/v1/devices/register", json={"enrollment_code": enrollment["enrollment_code"]})
    assert device.status_code == 201
    legacy = {"Authorization": f"Bearer {device.json()['device_token']}"}
    assert app_client.get(f"{CHAT}/history", headers=legacy).status_code == 403

    direct = {"email": f"separate-{uuid.uuid4().hex}@example.com", "password": "separate-chat-password"}
    assert app_client.put(f"/api/v1/participants/{code}/app-access", headers=staff_tokens["admin"],
                          json=direct).status_code == 204
    other = app_client.post("/api/v1/mobile/auth/login", json=direct | {
        "installation_id": str(uuid.uuid4()),
    }).json()
    assert not history(app_client, {"Authorization": f"Bearer {other['device_token']}"})["turns"]
    assert history(app_client, study)["turns"][0]["content"] == private


def test_paged_history_and_delete_do_not_recreate_old_messages(app_client, mock_deepseek):
    calls, _ = mock_deepseek
    headers = app_headers(app_client)
    initial = history(app_client, headers)
    for index in range(23):
        # La ruta local permite probar la paginación sin llamadas a DeepSeek.
        message = f"Me quiero suicidar. Mensaje de prueba {index}."
        assert turn(app_client, headers, initial["generation"], message).json()["saved"]
    newest = history(app_client, headers)
    assert len(newest["turns"]) == 20 and newest["next_before"]
    earlier = history(app_client, headers, f"?before={newest['next_before']}")
    assert len(earlier["turns"]) == 3 and earlier["next_before"] is None
    assert earlier["turns"][-1]["id"] < newest["turns"][0]["id"]
    assert newest["turns"][-1]["offer_study_request"]
    assert not calls

    cleared = app_client.delete(f"{CHAT}/history", headers=headers)
    assert cleared.status_code == 200 and not cleared.json()["turns"]
    assert cleared.json()["generation"] != initial["generation"]
    retry = turn(app_client, headers, initial["generation"], "Me quiero suicidar")
    assert retry.status_code == 409 and not history(app_client, headers)["turns"]


def test_clear_history_during_reply_keeps_conversation_empty(app_client, mock_deepseek, monkeypatch):
    from app.services import chat as service

    responding, resume = Event(), Event()

    async def complete(*args, **kwargs):
        responding.set()
        assert await asyncio.to_thread(resume.wait, 8)
        return service.ScreenedReply(risk="none", reply="Entiendo. Podemos hablar de lo que te preocupa.")

    monkeypatch.setattr(service, "complete", complete)
    headers = app_headers(app_client)
    generation = history(app_client, headers)["generation"]
    with ThreadPoolExecutor(max_workers=1) as worker:
        sending = worker.submit(turn, app_client, headers, generation, "Quiero hablar de un día difícil.")
        try:
            assert responding.wait(8)
            assert app_client.delete(f"{CHAT}/history", headers=headers).status_code == 200
        finally:
            resume.set()
        late_reply = sending.result(timeout=8)
    assert late_reply.status_code == 200 and not late_reply.json()["saved"]
    assert not history(app_client, headers)["turns"]


def test_invalid_turn_does_not_echo_content(app_client):
    headers = app_headers(app_client)
    invalid = app_client.post(f"{CHAT}/turns", headers=headers, json={"content": "private-chat-input"})
    assert invalid.status_code == 422 and "private-chat-input" not in invalid.text
