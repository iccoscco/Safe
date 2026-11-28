import uuid


MOBILE_AUTH = "/api/v1/mobile/auth"
PARTICIPANTS = "/api/v1/participants"
PASSWORD = "only-for-test-123!"


def _device_headers(login):
    return {"Authorization": f"Bearer {login.json()['device_token']}"}


def test_participant_password_login_device_rotation_and_logout(app_client, staff_tokens, sql):
    email = "mobile-password@example.com"
    response = app_client.post(PARTICIPANTS, headers=staff_tokens["researcher"], json={
        "consent_version": "v1", "app_access": {"email": email, "password": PASSWORD},
    })
    assert response.status_code == 201, response.text
    participant = response.json()["participant"]
    assert response.json()["enrollment_code"] is None
    assert sql("SELECT password_hash FROM identity.participant_accounts WHERE participant_id = %s",
               participant["id"])[0][0].startswith("$argon2id$")

    body = {"email": email.upper(), "password": PASSWORD, "installation_id": str(uuid.uuid4())}
    wrong = app_client.post(f"{MOBILE_AUTH}/login", json=body | {"password": "incorrect"})
    assert wrong.status_code == 401
    first = app_client.post(f"{MOBILE_AUTH}/login", json=body)
    assert first.status_code == 200, first.text
    assert first.json()["participant_code"] == participant["code"]
    assert app_client.get("/api/v1/devices/me", headers=_device_headers(first)).status_code == 200
    assert app_client.get("/api/v1/auth/me", headers=_device_headers(first)).status_code == 401

    second = app_client.post(f"{MOBILE_AUTH}/login", json=body)
    assert second.status_code == 200
    assert second.json()["device_id"] == first.json()["device_id"]
    assert app_client.post(f"{MOBILE_AUTH}/logout", headers=_device_headers(first)).status_code == 204
    assert app_client.get("/api/v1/devices/me", headers=_device_headers(second)).status_code == 200
    assert app_client.post(f"{MOBILE_AUTH}/logout", headers=_device_headers(second)).status_code == 204
    assert app_client.get("/api/v1/devices/me", headers=_device_headers(second)).status_code == 401

    device_id = second.json()["device_id"]
    assert app_client.post(f"/api/v1/devices/{device_id}/revoke", headers=staff_tokens["admin"]).status_code == 200
    assert app_client.post(f"{MOBILE_AUTH}/login", json=body).status_code == 403


def test_existing_participant_can_upgrade_same_device_to_account_login(app_client, staff_tokens, enrolled):
    code, old_headers, enrollment = enrolled
    old_id = app_client.get("/api/v1/devices/me", headers=old_headers).json()["id"]
    credentials = {"email": "mobile-migration@example.com", "password": PASSWORD}
    access_path = f"{PARTICIPANTS}/{code}/app-access"
    assert app_client.put(access_path, headers=staff_tokens["clinician"], json=credentials).status_code == 403
    assert app_client.put(access_path, headers=staff_tokens["admin"], json=credentials).status_code == 204
    assert app_client.post("/api/v1/devices/register", json={
        "enrollment_code": enrollment["enrollment_code"],
    }).status_code == 401

    login_body = credentials | {"installation_id": str(uuid.uuid4()), "pending_participant_code": code}
    assert app_client.post(f"{MOBILE_AUTH}/login", headers=old_headers,
                           json=login_body | {"pending_participant_code": "ANOTHER"}).status_code == 409
    result = app_client.post(f"{MOBILE_AUTH}/login", json=login_body, headers=old_headers)
    assert result.status_code == 200, result.text
    assert result.json()["device_id"] == old_id
    assert app_client.get("/api/v1/devices/me", headers=old_headers).status_code == 401

    assert app_client.post(f"{PARTICIPANTS}/{code}/withdraw", headers=staff_tokens["admin"], json={}).status_code == 204
    assert app_client.post(f"{MOBILE_AUTH}/login", json=login_body).status_code == 401


def test_app_access_rejects_duplicate_email_and_keeps_secrets_out_of_validation_errors(app_client, staff_tokens):
    body = {"consent_version": "v1", "app_access": {"email": "mobile-duplicate@example.com"}}
    assert app_client.post(PARTICIPANTS, headers=staff_tokens["admin"], json=body).status_code == 201
    assert app_client.post(PARTICIPANTS, headers=staff_tokens["admin"], json=body).status_code == 409
    body["app_access"]["password"] = "sensitive"
    rejected = app_client.post(PARTICIPANTS, headers=staff_tokens["admin"], json=body)
    assert rejected.status_code == 422
    assert "sensitive" not in rejected.text


def test_public_signup_login_and_logout_are_independent_of_the_study(app_client, sql):
    participant_count = sql("SELECT count(*) FROM core.participants")
    body = {"email": "public-signup@example.com", "password": PASSWORD, "installation_id": str(uuid.uuid4())}
    register = app_client.post(f"{MOBILE_AUTH}/register", json=body)
    assert register.status_code == 201, register.text
    account_id = register.json()["account_id"]
    token = register.json()["session_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert sql("SELECT count(*) FROM core.participants") == participant_count
    assert sql("SELECT password_hash FROM identity.app_accounts WHERE id = %s", account_id)[0][0].startswith("$argon2id$")
    assert app_client.get(f"{MOBILE_AUTH}/me", headers=headers).status_code == 204
    assert app_client.get("/api/v1/devices/me", headers=headers).status_code == 401
    assert app_client.get("/api/v1/auth/me", headers=headers).status_code == 401

    assert app_client.post(f"{MOBILE_AUTH}/register", json=body | {"email": body["email"].upper()}).status_code == 409
    assert app_client.post(f"{MOBILE_AUTH}/login", json=body | {"password": "incorrect"}).status_code == 401
    login = app_client.post(f"{MOBILE_AUTH}/login", json=body)
    assert login.status_code == 200, login.text
    assert login.json()["account_id"] == account_id
    assert app_client.get(f"{MOBILE_AUTH}/me", headers=headers).status_code == 401

    current_headers = {"Authorization": f"Bearer {login.json()['session_token']}"}
    assert app_client.post(f"{MOBILE_AUTH}/logout", headers=current_headers).status_code == 204
    assert app_client.get(f"{MOBILE_AUTH}/me", headers=current_headers).status_code == 401


def test_public_signup_with_a_participant_email_does_not_grant_study_access(app_client, staff_tokens):
    email = "personal-and-study@example.com"
    enrolled = app_client.post(PARTICIPANTS, headers=staff_tokens["researcher"], json={
        "consent_version": "v1", "app_access": {"email": email, "password": PASSWORD},
    })
    assert enrolled.status_code == 201, enrolled.text
    body = {"email": email, "password": "different-public-password", "installation_id": str(uuid.uuid4())}
    assert app_client.post(f"{MOBILE_AUTH}/register", json=body).status_code == 201
    personal = app_client.post(f"{MOBILE_AUTH}/login", json=body)
    assert personal.status_code == 200
    assert "participant_code" not in personal.json()
    study = app_client.post(f"{MOBILE_AUTH}/login", json=body | {"password": PASSWORD})
    assert study.status_code == 200
    assert study.json()["participant_code"] == enrolled.json()["participant"]["code"]
