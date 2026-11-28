import uuid

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.services.crypto import auth_attempt_hmac


def test_deployed_environment_requires_valid_identity_and_signing_keys():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret="dev-only-change-me-dev-only-change-me")
    with pytest.raises(ValidationError, match="Fernet"):
        Settings(environment="pilot", jwt_secret="a" * 32, identity_hmac_key="b" * 32,
                 identity_encryption_key="!" * 40)
    assert Settings(environment="pilot", jwt_secret="a" * 32, identity_hmac_key="b" * 32,
                    identity_encryption_key=Fernet.generate_key().decode()).environment == "pilot"


@pytest.mark.parametrize("login_path,scope", [
    ("/api/v1/auth/login", "staff-password"),
    ("/api/v1/mobile/auth/login", "mobile-password"),
])
def test_failed_password_attempts_persist_until_the_window_expires(
    app_client, staff_tokens, sql, monkeypatch, login_path, scope,
):
    monkeypatch.setattr(get_settings(), "auth_account_attempts", 2)
    email = f"limit-{scope}@example.com"
    credentials = {"email": email, "password": "only-for-qa-password!", "installation_id": str(uuid.uuid4())}
    if scope == "mobile-password":
        assert app_client.post("/api/v1/mobile/auth/register", json=credentials).status_code == 201
    else:
        payload = {"email": email, "password": credentials["password"], "full_name": "Test limit", "role": "researcher"}
        assert app_client.post("/api/v1/auth/staff", headers=staff_tokens["admin"], json=payload).status_code == 201

    for entered in (email, email.upper()):
        wrong = app_client.post(login_path, json=credentials | {"email": entered, "password": "bad-password"})
        assert wrong.status_code == 401
    blocked = app_client.post(login_path, json=credentials)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["Retry-After"]) <= 900

    key = auth_attempt_hmac(f"{scope}:account", email)
    assert sql("SELECT attempts FROM admin.auth_attempts WHERE key = %s", key) == [(2,)]
    sql("UPDATE admin.auth_attempts SET expires_at = now() - interval '1 second' WHERE key = %s", key)
    assert app_client.post(login_path, json=credentials).status_code == 200
    assert sql("SELECT attempts FROM admin.auth_attempts WHERE key = %s", key) == []


def test_registration_source_limit_is_shared_across_emails(app_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_registration_attempts", 2)
    body = {"password": "only-for-qa-password!", "installation_id": str(uuid.uuid4())}
    path = "/api/v1/mobile/auth/register"
    source = TestClient(app_client.app, client=("198.51.100.7", 10000))
    other_source = TestClient(app_client.app, client=("198.51.100.8", 10000))
    for i in range(2):
        assert source.post(path, json=body | {"email": f"origin-limit-{i}@example.com"}).status_code == 201
    blocked = source.post(path, json=body | {"email": "origin-limit-2@example.com"},
                          headers={"X-Forwarded-For": "203.0.113.3"})
    assert blocked.status_code == 429
    assert other_source.post(path, json=body | {"email": "origin-limit-2@example.com"}).status_code == 201


def test_device_registration_limits_repeated_invalid_codes(app_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_registration_attempts", 1)
    source = TestClient(app_client.app, client=("198.51.100.9", 10000))
    path = "/api/v1/devices/register"
    assert source.post(path, json={"enrollment_code": "AAAA-BBBB"}).status_code == 401
    assert source.post(path, json={"enrollment_code": "CCCC-DDDD"}).status_code == 429
